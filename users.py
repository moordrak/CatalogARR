"""Users, passwords and sessions. Forgotten password: python3 users.py <data folder> <username>"""
import getpass, hashlib, hmac, json, os, re, secrets, sys, threading, time

COST = (2 ** 15, 8, 3)  # scrypt n, r, p
LIFETIME = 30 * 86400
MIN_LENGTH = 10
THEMES = ("cinema", "classic")  # the first is used until someone chooses
LOCK, HASHING = threading.RLock(), threading.Lock()  # HASHING: passwords are hashed one at a time, to save memory
attempts = {}


class UserError(Exception):
    """A message the user sees."""


def load(folder, name, default):
    try:
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save(folder, name, d):
    path = os.path.join(folder, name)
    with open(os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    if os.name == "posix" and os.getuid() == 0:  # the forgotten password command runs as root
        m = os.stat(folder)
        os.chown(path + ".new", m.st_uid, m.st_gid)
    os.replace(path + ".new", path)


def load_all(folder):
    return load(folder, "users.json", [])


def compute(password, salt, n, r, p):
    with HASHING:
        return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=n, r=r, p=p, maxmem=2 ** 27, dklen=32).hex()


def make_hash(password):
    if not isinstance(password, str) or not MIN_LENGTH <= len(password) <= 200:
        raise UserError("The password must have at least %d characters." % MIN_LENGTH)
    salt = secrets.token_hex(16)
    return [salt, compute(password, salt, *COST), *COST]


def matches(stored, password):
    salt, h, n, r, p = stored
    return hmac.compare_digest(h, compute(password[:200], salt, n, r, p))


def create(folder, name, password, can_add, admin=False):
    if not isinstance(name, str) or not re.fullmatch(r"[\w.@-]{2,32}", name := name.strip()):
        raise UserError("The username must have 2 to 32 letters or digits, without spaces.")
    z = make_hash(password)
    with LOCK:
        k = load_all(folder)
        if admin and k:
            raise UserError("The first account already exists.")
        if any(x["name"].casefold() == name.casefold() for x in k):
            raise UserError("This username is already taken.")
        if len(k) >= 100:
            raise UserError("There are too many users.")
        n = {"id": secrets.token_hex(6), "name": name, "password": z, "admin": admin, "can_add": admin or can_add is True, "list_key": secrets.token_hex(16)}
        save(folder, "users.json", k + [n])
    return n


def list_file(k):
    return "my-list-%s.json" % k["id"]


def public(k):
    return {"id": k["id"], "name": k["name"], "admin": k["admin"], "canAdd": k["can_add"], "theme": k.get("theme", THEMES[0])}


def sign_in(folder, name, password):
    if not isinstance(name, str) or not isinstance(password, str):
        raise ValueError
    who = name.strip().casefold()[:64]
    with LOCK:  # an attempt is counted before the check, so simultaneous attempts cannot slip past the counter
        n, until = attempts.get(who, (0, 0))
        if time.monotonic() < until:
            raise UserError("Too many attempts. Try again in a minute.")
        if len(attempts) > 1000:
            attempts.clear()
        attempts[who] = (0, time.monotonic() + 60) if n >= 4 else (n + 1, 0)
    k = next((x for x in load_all(folder) if x["name"].casefold() == who), None)
    # an unknown name takes just as long
    if not matches(k["password"] if k else ["00", "", *COST], password) or not k:
        raise UserError("The username or password is not correct.")
    with LOCK:
        attempts.pop(who, None)
    return k


def fingerprint(t):
    return hashlib.sha256(t.encode()).hexdigest()


def open_session(folder, k):
    t = secrets.token_urlsafe(32)
    with LOCK:
        s = {o: v for o, v in load(folder, "sessions.json", {}).items() if v[1] > time.time()}
        s[fingerprint(t)] = [k["id"], int(time.time()) + LIFETIME]
        save(folder, "sessions.json", s)
    return t


def close(folder, who=None, token=None, keep=None):
    """Ends one session (token) or all sessions of a user (who), except the given one (keep)."""
    with LOCK:
        s = load(folder, "sessions.json", {})
        save(folder, "sessions.json", {o: v for o, v in s.items() if not (token and o == fingerprint(token) or who and v[0] == who and not (keep and o == fingerprint(keep)))})


def from_session(folder, token):
    v = load(folder, "sessions.json", {}).get(fingerprint(token)) if token else None
    return next((k for k in load_all(folder) if k["id"] == v[0]), None) if v and v[1] > time.time() else None


def from_key(folder, list_key):
    return next((k for k in load_all(folder) if hmac.compare_digest(k["list_key"], list_key)), None)


def change(folder, i, **fields):
    with LOCK:
        k = load_all(folder)
        next(x for x in k if x["id"] == i).update(fields)
        save(folder, "users.json", k)


def set_password(folder, i, password, keep=None):
    change(folder, i, password=make_hash(password))
    close(folder, who=i, keep=keep)


def set_theme(folder, i, theme):
    if theme not in THEMES:
        raise ValueError
    change(folder, i, theme=theme)


def manage(folder, d):
    """Commands of the administrator, whose own account cannot be removed."""
    if d["action"] == "add":
        create(folder, d["name"], d["password"], d.get("canAdd"))
    else:
        k = next((k for k in load_all(folder) if k["id"] == d["id"] and not k["admin"]), None)
        if not k:
            raise ValueError
        if d["action"] == "remove":
            with LOCK:
                save(folder, "users.json", [x for x in load_all(folder) if x["id"] != k["id"]])
                close(folder, who=k["id"])
                try:
                    os.remove(os.path.join(folder, list_file(k)))
                except FileNotFoundError:
                    pass
        elif d["action"] == "password":
            set_password(folder, k["id"], d["password"])
        elif d["action"] == "rights" and isinstance(d["canAdd"], bool):
            change(folder, k["id"], can_add=d["canAdd"])
        else:
            raise ValueError
    return [public(k) for k in load_all(folder)]


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    who = next((k for k in load_all(sys.argv[1]) if k["name"].casefold() == sys.argv[2].casefold()), None)
    if not who:
        sys.exit("There is no user with this name.")
    try:
        set_password(sys.argv[1], who["id"], getpass.getpass("New password: "))
    except UserError as e:
        sys.exit(str(e))
    print("The password has been changed.")
