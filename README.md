# CatalogARR

A self-hosted page with film and series lists, ranked by IMDb ratings, that Radarr and Sonarr can import. It needs only Python 3, with no extra packages, and no API key for the lists.

## What it does

- Top lists of films and series, popular titles, upcoming titles, and critics' lists (Sight and Sound, Metacritic, Rotten Tomatoes, AFI).
- Your own top lists by genre and years, in the order you choose.
- Sign-in with several users. Everyone has their own list.
- Optional connection to Radarr and Sonarr: see what is already in the library and add titles with one click.
- Users can request titles. The administrator approves or declines them.
- Titles added from the page are tagged with the name of the user in Radarr and Sonarr.

## Install

For Debian 13 with systemd, for example in an LXC container. As root, in the folder with these files:

```bash
bash instaliraj.sh
```

The script runs the tests, installs the page on port 80 and downloads the lists, which can take several minutes. Lists refresh once a day. Run the same script to upgrade.

Then open the page and create the first account **straight away**: whoever creates it becomes the administrator.

## Radarr and Sonarr

- **To add titles from the page:** Settings, Radarr and Sonarr. Enter the address and the API key of each program.
- **To import a list automatically:** open a list, click Export list and copy its address. In Radarr use *StevenLu Custom*, in Sonarr use *Custom List*.

List addresses work without signing in, because Radarr and Sonarr have to read them. The address of a personal list contains a secret key, so do not share it.

## Security

- Passwords are stored only as scrypt hashes. API keys stay on the server, in a file only the service can read, and are never sent to the browser.
- The page itself uses plain HTTP. Use it on your home network, and put it behind a reverse proxy with HTTPS that sends `X-Forwarded-Proto`. It is not meant to be open to the internet.

Forgotten password, as root:

```bash
python3 /opt/imdb-lista/korisnici.py /var/lib/imdb-lista USERNAME
```

## Tests

```bash
python3 -B -m unittest test_web test_programi test_korisnici
```

## Sources

Ratings come from the [IMDb non-commercial datasets](https://developer.imdb.com/non-commercial-datasets/), so use this page for personal, non-commercial purposes only. Other data comes from MDBList, Cinemeta, TVmaze and Wikidata. Trailers play from YouTube.

CatalogARR is not affiliated with IMDb, TheTVDB, Metacritic, Rotten Tomatoes, YouTube, Radarr or Sonarr. Their names and logos belong to their owners.

The code comments are in Croatian.
