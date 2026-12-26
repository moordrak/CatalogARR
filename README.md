# CatalogARR

A self-hosted page with film and series lists, ranked by IMDb ratings, that Radarr and Sonarr can import. It needs only Python 3 and no API key for the lists. Pillow is used for the cover images of Jellyfin collections; everything else works without it.

## What it does

- Top lists of films and series, popular titles, upcoming titles, and critics' lists (Sight and Sound, Metacritic, Rotten Tomatoes, AFI).
- Your own top lists by genre and years, in the order you choose.
- Search by people, genre, years, rating, runtime, language and country in any combination. A search can be saved as a list that keeps itself up to date.
- Two themes. Cinema shows one title at a time on a big picture, with critic scores and the main actors; click a person to see everything they worked on. Classic is a menu and a wall of posters. Everyone chooses their own under Settings, Theme.
- Sign-in with several users. Everyone has their own list.
- Optional connection to Radarr and Sonarr: see what is already in the library and add titles with one click, or keep whole lists in sync.
- Users can request titles. The administrator approves or declines them.
- Titles added from the page are tagged with the name of the user in Radarr and Sonarr.
- Optional collections in Jellyfin, on one or more servers: each list becomes a collection with the titles you already have.
- Optional button that opens a title in Jellyfin, and announced titles shown there as two libraries.

![The Cinema theme](images/cinema.jpg)

| Search in Cinema | The Classic theme |
| --- | --- |
| ![Search in the Cinema theme](images/search-cinema.jpg) | ![Top 250 films in the Classic theme](images/films.jpg) |

| Requests | Settings |
| --- | --- |
| ![Requests waiting for approval](images/requests.jpg) | ![Settings](images/settings.jpg) |

| Details of a title | Announced titles in Jellyfin |
| --- | --- |
| ![Details with the languages and the play button](images/details.jpg) | ![Coming to cinemas and Coming to TV in Jellyfin](images/coming.jpg) |

Collections in Jellyfin, with covers made by CatalogARR:

![Collections in Jellyfin](images/collections.jpg)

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
- **To search only some indexers:** tick them under Radarr or Sonarr in the same place. This is for the first search of a title added from the page; what the programs find later by themselves, and lists they read by themselves, can come from any indexer.
- **To keep a list in sync:** open a list and click Sync with Radarr (or Sonarr for series). Choose the quality profile and folder. The window says how many titles will be added. CatalogARR then makes an import list in that program, which reads the list by itself, Radarr once a day and Sonarr every 6 hours. The same button stops it; titles already added stay.
- **To do the same by hand:** click Export list and copy the address. In Radarr use *StevenLu Custom*, in Sonarr use *Custom List*.

The button refuses to work while Clean Library Level is turned on in Radarr or Sonarr, because they would then remove everything that is on no list.

List addresses work without signing in, because Radarr and Sonarr have to read them. The address of a personal list contains a secret key, so do not share it.

## Search

Open Search in the menu and combine what you want: a person (actor, director, writer, producer, composer or cinematographer), genre, years, rating, votes, runtime, original language and country. The administrator can save a search as a list. It then works like any other list, with its own address and collection, and new titles join it by themselves.

![Search with filters](images/search.jpg)

- The search covers the films, TV films, series and miniseries that have at least 100 votes on IMDb. Titles with fewer than 1000 votes appear only when you ask for them, and have no language and country.
- The people come from the IMDb datasets, which hold only the main people of a title, about ten actors. Small and guest roles are missing.
- Languages and countries come from Wikidata. The first download takes about half an hour in the background, so these two filters fill up gradually.
- Once a week CatalogARR downloads about 1.4 GB from IMDb for the search. The files are read while they download and are not saved; the finished database takes about 130 MB.

## Jellyfin collections

Settings, Jellyfin collections. Add each server with its address and an API key (in Jellyfin: Dashboard, API Keys), then untick the lists you do not want.

- A collection has the same name as the list and holds the titles from it that are in the Jellyfin library, matched by IMDb id (series also by TVDB id). A list without any such title gets no collection.
- When a film and a series list share a name, the second collection gets the addition "series". When you already have a collection with that name, the new one gets the addition "(CatalogARR)".
- In Jellyfin these collections come before all others, in the same order as in the menu of CatalogARR. A hidden sort title does that, the names stay as they are.
- Collections are updated when the lists or settings change and once an hour. Only collections made by CatalogARR are changed or removed; your own stay as they are.
- Each collection gets a cover image: the name of the list over a wall of its posters. CatalogARR draws it itself, and makes it again when the first titles or the name of the list change. A checkbox in the settings turns this off; covers already sent stay.
- Titles that are in Jellyfin get a button in their details that opens them there. The servers are asked only when the button is clicked, and the first one that responds is used, so a second server can serve as a backup. The name, the logo and the address of the button are in the settings.
- Announced titles can be shown too. "Coming to cinemas" and "Coming to TV" then become two libraries instead of collections, with a poster, a description and the date of each title, and nothing to play. CatalogARR writes these placeholders to the folder `coming` in its data folder (`/var/lib/catalogarr/coming`, or `/data/coming` in Docker). Mount a folder there that Jellyfin can also see, for example from a NAS, then turn it on in the settings and enter the path as Jellyfin sees it. All your Jellyfin servers must see it under the same path. Users who may not see all libraries need access to these two in Jellyfin.
- My list is personal, so it does not become a collection.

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
python3 -B -m unittest test_web test_programs test_users test_jellyfin test_coming test_covers test_search test_extras
```

## Sources

Ratings come from the [IMDb non-commercial datasets](https://developer.imdb.com/non-commercial-datasets/), so use this page for personal, non-commercial purposes only. Other data comes from MDBList, Cinemeta, [TVmaze](https://www.tvmaze.com) (CC BY-SA) and Wikidata. Photos of people come from Wikimedia Commons; the page of a person links to the photo with its author and license. Trailers play from YouTube.

CatalogARR is not affiliated with IMDb, TheTVDB, Metacritic, Rotten Tomatoes, YouTube, Radarr or Sonarr. Their names and logos belong to their owners.

The font on the covers is Open Sans, under the SIL Open Font License (`fonts/OpenSans-OFL.txt`).

## License

The code is under the [MIT License](LICENSE). Logos, posters and list data belong to their owners.
