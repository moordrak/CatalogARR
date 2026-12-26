# Changelog

## v2.0.0

A new look.

- A new theme, Cinema, which is now the default: one title at a time on a big picture, with a row of posters below. It has a page width for landscape and portrait screens and for phones, and a button that makes all text larger or smaller.
- Critic scores from Rotten Tomatoes and Metacritic, ratings of series from TVmaze, the number of seasons, and the main actors with photos. Click a score to open its page; click an actor, director or writer to see everything they worked on.
- The search can look for a title too. Its posters have the size and shape of the posters on the lists, over the picture of the first title found, each on a card with its scores on Rotten Tomatoes and Metacritic, for series also on TVmaze. A green tick means the title is in the library; a yellow arrow adds it to Radarr or Sonarr after a question.
- On phones the text of the cinema theme is smaller and the search shows three posters in a row.
- From the titles of a person, Open in search continues in the search, where they can be filtered and saved as a list.
- On phones the row of posters follows the finger, also when you swipe over the text and the picture above it.
- The version is shown under the name of the page.
- For titles added from the page you can choose which Radarr and Sonarr indexers are searched, under Settings, Radarr and Sonarr. The page says what was found.
- The look from before is still there as the theme Classic. Everyone chooses their own under Settings, Theme.

The search data is downloaded again after the update, because it now holds the order of the credits. Until then the actors have no photos and cannot be clicked. The scores and photos follow in the background.

## v1.6.0

Keep lists in sync.

- A button on each list that keeps it in sync with Radarr or Sonarr. It makes the import list there, and removes it again.
- A broken connection no longer ends the download of languages and countries for the day.

## v1.5.0

Search.

- A search through all films and series on IMDb with enough votes: by actor, director, writer, producer, composer or cinematographer, genre, years, rating, votes, runtime, original language and country, in any combination.
- A search can be saved as a list for Radarr, Sonarr and Jellyfin. New titles join it by themselves.
- Up to 50 own lists instead of 20.

The search needs data from IMDb, about 1.4 GB once a week, which is read while it downloads and takes about 130 MB when finished. After the update the search is ready in a few minutes, the languages and countries in about half an hour.

## v1.4.0

Jellyfin.

- Collections in Jellyfin made from the lists, on one or more servers, with the titles you already have. They update by themselves and come first in Jellyfin, in the order of the menu.
- A cover image for each collection, drawn by CatalogARR from the posters of the list.
- A play button in the details of a title that opens it in Jellyfin. When the first server does not respond, the next one is used. The name, logo and address of the button are settings.
- Announced titles as two Jellyfin libraries, "Coming to cinemas" and "Coming to TV", with a poster, a description and the date. This is off until you turn it on and needs a folder that Jellyfin can see.
- The original language of a title in its details.

Pillow is now used for the cover images. The Docker image and the installer bring it along. The first refresh after the update takes a few minutes longer, because the languages are downloaded.

## v1.3.0

The first public release.

- Top lists of films and series ranked by IMDb ratings, popular titles, upcoming titles and critics' lists.
- Your own top lists by genre and years, in the order you choose.
- Sign-in with several users. Everyone has their own list.
- List addresses that Radarr and Sonarr can import.
- Optional connection to Radarr and Sonarr: see what is in the library, add titles with one click, and filter any list by what is or is not in the library.
- Requests that the administrator approves or declines. Added titles are tagged with the name of the user.
- Installation with a menu on Proxmox VE, with Docker (amd64 and arm64), or on Debian.
