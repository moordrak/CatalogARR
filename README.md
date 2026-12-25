# CatalogARR

A self-hosted page with film and series lists, ranked by IMDb ratings, that Radarr and Sonarr can import. It needs only Python 3, with no extra packages, and no API key for the lists.

## What it does

- Top lists of films and series, popular titles, upcoming titles, and critics' lists (Sight and Sound, Metacritic, Rotten Tomatoes, AFI).
- Your own top lists by genre and years, in the order you choose.
- Sign-in with several users. Everyone has their own list.
- Optional connection to Radarr and Sonarr: see what is already in the library and add titles with one click.
- Users can request titles. The administrator approves or declines them.
- Titles added from the page are tagged with the name of the user in Radarr and Sonarr.

![Top 250 films](images/films.jpg)

| Requests | Settings |
| --- | --- |
| ![Requests waiting for approval](images/requests.jpg) | ![Settings](images/settings.jpg) |

## Install

After any of these, open the page and create the first account **straight away**: whoever creates it becomes the administrator. The first lists appear in about a minute; descriptions and links to other sites follow in the background within a few minutes.

### Proxmox VE

Run this in the shell of the Proxmox host (version 8 or newer):

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/moordrak/CatalogARR/main/proxmox/catalogarr.sh)"
```

![Proxmox installer](images/proxmox.jpg)

It creates an unprivileged Debian 13 container with 1 core, 512 MB of memory and a 4 GB disk. Choose the advanced install to set the container ID, network, VLAN, storage and everything else yourself.

To upgrade, run `update` in the container.

### Docker

```bash
curl -fsSLO https://raw.githubusercontent.com/moordrak/CatalogARR/main/docker-compose.yml
docker compose up -d
```

The page is then on port 8080. Data is kept in the `catalogarr` volume. To upgrade:

```bash
docker compose pull && docker compose up -d
```

### Debian

On Debian 13 with systemd, as root, in a copy of this repository:

```bash
bash install.sh
```

The page is then on port 80. Run the same script from a newer copy to upgrade.

## Radarr and Sonarr

- **To add titles from the page:** Settings, Radarr and Sonarr. Enter the address and the API key of each program.
- **To import a list automatically:** open a list, click Export list and copy its address. In Radarr use *StevenLu Custom*, in Sonarr use *Custom List*.

List addresses work without signing in, because Radarr and Sonarr have to read them. The address of a personal list contains a secret key, so do not share it.

## Security

- Passwords are stored only as scrypt hashes. API keys stay on the server, in a file only the service can read, and are never sent to the browser.
- The page itself uses plain HTTP. Use it on your home network, and put it behind a reverse proxy with HTTPS that sends `X-Forwarded-Proto`. It is not meant to be open to the internet.

Forgotten password:

```bash
# Proxmox container or Debian, as root
python3 /opt/catalogarr/users.py /var/lib/catalogarr USERNAME
# Docker
docker exec -it catalogarr python users.py /data USERNAME
```

## Tests

```bash
python3 -B -m unittest test_web test_programs test_users
```

## Sources

Ratings come from the [IMDb non-commercial datasets](https://developer.imdb.com/non-commercial-datasets/), so use this page for personal, non-commercial purposes only. Other data comes from MDBList, Cinemeta, TVmaze and Wikidata. Trailers play from YouTube.

CatalogARR is not affiliated with IMDb, TheTVDB, Metacritic, Rotten Tomatoes, YouTube, Radarr or Sonarr. Their names and logos belong to their owners.

## License

The code is under the [MIT License](LICENSE). Logos, posters and list data belong to their owners.
