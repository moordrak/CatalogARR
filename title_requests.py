"""Requests of users who may not add titles themselves: the administrator approves or declines them."""
import threading, time
import programs, users

LOCK = threading.RLock()
MAX_OPEN = 100  # open requests per user


def load_all(folder):
    return users.load(folder, "requests.json", [])


def save(folder, l):
    users.save(folder, "requests.json", l)


def waiting_names(folder, i):
    """Who is waiting for this title, in the order they asked."""
    name = {k["id"]: k["name"] for k in users.load_all(folder)}
    return [name[z["user"]] for z in load_all(folder) if z["title"]["id"] == i and z["waiting"] and z["user"] in name]


def listing(folder, k):
    """The administrator sees everything that is waiting, others only their own requests."""
    d = {}
    for z in load_all(folder):
        if z["waiting"] if k["admin"] else z["user"] == k["id"]:
            d.setdefault(z["title"]["id"], {"title": z["title"], "state": "waiting" if z["waiting"] else "declined"})
    return [{**z, "users": waiting_names(folder, i)} if k["admin"] else z for i, z in d.items()]


def remove(folder, title=None, user=None):
    with LOCK:
        save(folder, [z for z in load_all(folder) if not ((title is None or z["title"]["id"] == title) and (user is None or z["user"] == user))])


def add(folder, f, k=None):
    """Adds the title with the tags of everyone who asked for it, which closes their requests."""
    with LOCK:
        who = waiting_names(folder, f["id"])
        if k and k["name"] not in who:
            who.insert(0, k["name"])
        if not who:
            raise ValueError
        s = programs.add(folder, f, f["kind"], who)
        remove(folder, title=f["id"])
    return s


def send(folder, k, f):
    name = programs.program_for(f["kind"])
    if name not in programs.load(folder):
        raise programs.UserError("%s is not connected yet." % programs.NAMES[name])
    with LOCK:
        l = [z for z in load_all(folder) if (z["title"]["id"], z["user"]) != (f["id"], k["id"])]
        if sum(z["waiting"] for z in l if z["user"] == k["id"]) >= MAX_OPEN:
            raise programs.UserError("You already have %d open requests." % MAX_OPEN)
        save(folder, l + [{"title": f, "user": k["id"], "waiting": True, "when": int(time.time())}])


def decide(folder, i, approve):
    with LOCK:
        l = load_all(folder)
        these = [z for z in l if z["title"]["id"] == i and z["waiting"]]
        if not these:
            raise programs.UserError("This request is no longer open.")
        if approve:
            add(folder, these[0]["title"])
        else:
            for z in these:
                z["waiting"] = False
            save(folder, l)
