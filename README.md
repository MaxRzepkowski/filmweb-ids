# filmweb-ids

**An independent project, not affiliated with or endorsed by Filmweb.**

A map of [Filmweb](https://www.filmweb.pl) film and series IDs to TMDB, IMDb and Wikidata, rebuilt
every day from [Wikidata](https://www.wikidata.org). It lets tools that move ratings or watch
history out of Filmweb match titles by ID instead of guessing by title and year.

Wikidata is the only source. No request is ever sent to Filmweb.

<!-- last-update:start -->
Last updated on 2027-01-02 at 10:27 UTC, 104,566 titles ([history](https://github.com/MaxRzepkowski/filmweb-ids/commits/main/v1/filmweb.json)).
<!-- last-update:end -->

## Using the map

```
https://raw.githubusercontent.com/MaxRzepkowski/filmweb-ids/main/v1/filmweb.json
```

The file is a list of titles. Each record links the IDs of one title, and none of them is more
important than another, so the same file answers any direction: Filmweb to TMDB, IMDb to Filmweb,
Wikidata to IMDb and so on. Download it once per import, or cache it: it changes at most once a
day. Keep the URL configurable in your tool.

```json
{
  "schemaVersion": 1,
  "source": "Wikidata",
  "license": "CC0-1.0",
  "titles": [
    {"wikidata": "Q44578", "filmweb": 187, "imdb": "tt0120338", "tmdb": {"type": "movie", "id": 597}},
    {"wikidata": "Q600", "filmweb": 6000, "imdb": null, "tmdb": null}
  ]
}
```

Every record has the same four fields:

| field | value |
|---|---|
| `wikidata` | Wikidata item ID, e.g. `"Q44578"` |
| `filmweb` | Filmweb film or series ID, the number at the end of a Filmweb title URL |
| `imdb` | IMDb title ID, e.g. `"tt0120338"`, or `null` |
| `tmdb` | `{"type": "movie" \| "tv", "id": <integer>}`, or `null`; `type` matches the TMDB URL path (`/movie/{id}`, `/tv/{id}`) |

**Each ID appears in at most one record**, so a lookup by any of them finds one title or none.
Build an index on the field you start from:

```js
const { titles } = await (await fetch(url)).json();

const byFilmweb  = new Map(titles.map(t => [t.filmweb, t]));
const byWikidata = new Map(titles.map(t => [t.wikidata, t]));
const byImdb     = new Map(titles.filter(t => t.imdb).map(t => [t.imdb, t]));
const byTmdb     = new Map(titles.filter(t => t.tmdb).map(t => [`${t.tmdb.type}/${t.tmdb.id}`, t]));

byFilmweb.get(187).tmdb;          // {type: "movie", id: 597}
byImdb.get("tt0120338").filmweb;  // 187
byTmdb.get("movie/597").wikidata; // "Q44578"
```

TMDB numbers movies and series separately, so a TMDB ID is only unique together with its type.
When `tmdb` is `null` but `imdb` is set, TMDB's
[`/find` endpoint](https://developer.themoviedb.org/reference/find-by-id) with
`external_source=imdb_id` usually finds the title.

Also in [`v1/`](v1/): [`filmweb.schema.json`](v1/filmweb.schema.json), the JSON Schema of the
file, and [`meta.json`](v1/meta.json) with the date of the last change, counts, the exact query
and every case the rules below left out.

### Stability

`schemaVersion` changes only with a breaking change (a removed field, or a changed type or meaning),
and a new version is published under a new path (`v2/`) while `v1/` keeps being updated for a
transition period. New fields may appear within version 1, so ignore fields you do not know.
A daily run that fails or looks wrong never replaces the file: the previous version stays.

### Rules

The map mirrors Wikidata and never guesses. Where Wikidata gives more than one answer, the
uncertain ID is left out and the case is listed in [`WIKIDATA-FIXES.md`](WIKIDATA-FIXES.md):

| In Wikidata | In the map |
|---|---|
| several Filmweb IDs on one item | the title is left out |
| several IMDb IDs on one item | `imdb` is `null` |
| several TMDB IDs on one item | `tmdb` is `null` |
| exactly one TMDB movie ID and one TMDB TV series ID on one item | `tmdb` is `null`, listed in a section of its own: TMDB often lists a TV film both as a movie and as a miniseries, but a wrong ID looks the same, so each one is worth a check |
| one Filmweb ID on several items | those titles are left out |
| one IMDb or TMDB ID on several items | it is left out of all of them |
| a value in a wrong format | the value is ignored |
| several IDs, one for each work, on an item Wikidata keeps as several works: a [film in two parts](https://www.wikidata.org/wiki/Q127402430), a [conflation](https://www.wikidata.org/wiki/Q14946528) such as language versions shot separately, or a [film series](https://www.wikidata.org/wiki/Q24856) | as above, but listed apart: Wikidata intends it, so there is nothing to fix (one TMDB number given both as a movie and as a TV series is still a fix) |

The summary of each daily run lists every case that is new since the run before, so a new one
gets a look even in a section of cases that are fine.

Only best-ranked values count: when an item has preferred values for a property, its normal ones
are skipped, and deprecated values are never used.

## Fixing a wrong or missing mapping

Fix it in Wikidata. This repository holds no manual corrections; the next daily run picks the
change up. [`WIKIDATA-FIXES.md`](WIKIDATA-FIXES.md) lists the items each run found to need fixing,
with links.

1. Find the title's item on [Wikidata](https://www.wikidata.org) (search by title, or by Filmweb
   ID with `haswbstatement:P5032=<id>`).
2. Check or add these statements:
   - [P5032](https://www.wikidata.org/wiki/Property:P5032) Filmweb.pl film ID,
   - [P4947](https://www.wikidata.org/wiki/Property:P4947) TMDB movie ID,
   - [P4983](https://www.wikidata.org/wiki/Property:P4983) TMDB TV series ID,
   - [P345](https://www.wikidata.org/wiki/Property:P345) IMDb ID.
3. If a Filmweb ID sits on the wrong item, remove it there or mark it as deprecated.

If you would rather not edit Wikidata, [open an issue](../../issues/new/choose) with the Filmweb ID
and the expected TMDB or IMDb ID.

## License

- Data in [`v1/`](v1/): [CC0 1.0](v1/LICENSE), as is Wikidata. Use it for anything, commercial use
  included, without asking or attribution.
- Code: [MIT](LICENSE).
