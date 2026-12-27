# tronbyt-alamo-showtimes

A [Tronbyt](https://github.com/tronbyt/server) app that scrolls through the movies, posters and showtimes at one Alamo Drafthouse theater. It supports 64x32 and 128x64 displays.

![The app scrolling through sample movies on a 128x64 display](preview.gif)

On a 64x32 display:

![The app scrolling through sample movies on a 64x32 display](preview_64x32.gif)

*Rendered with Pixlet from made-up movies and posters.*

This is an unofficial project, not affiliated with or endorsed by Alamo Drafthouse.

## Setup

Download the zip from the [latest release](https://github.com/mstemm/tronbyt-alamo-showtimes/releases/latest) and upload it to your Tronbyt server, then add the app to your device. No account or API key is needed.

To install by hand, keep `manifest.yaml` next to `alamo_showtimes.star`: it enables full resolution on 128x64 displays.

## Settings

| Setting | Options | Default |
| --- | --- | --- |
| Theater | One of the Alamo Drafthouse locations | San Francisco (New Mission) |
| Day | Today, tomorrow or the day after | Today |
| Scroll speed | Slow, normal or fast | Normal |

## Reading the display

The header shows the theater and the day. Below it, movies are ordered by their next showtime.

| Showtime color | Meaning |
| --- | --- |
| Blue | Tickets available |
| Yellow | Tickets available, shown on 35mm or 70mm film |
| Red | Sold out |

- Times are local to the theater. Morning times end in `a`; the rest are PM.
- Showings that have already started are left out.
- Titles longer than three lines are cut off.
- A gray box means that the poster is missing.

| Message | Meaning |
| --- | --- |
| No more shows | Nothing is left today |
| No shows listed | Nothing is on sale yet for that day |
| Alamo error *N* | The Alamo Drafthouse site returned HTTP status *N* |

## Data source

Showtimes come from the schedule feed behind [drafthouse.com](https://drafthouse.com), which is undocumented and could change. The app caches showtimes for 10 minutes and posters for a day.

Theaters are listed in `THEATERS` at the top of `alamo_showtimes.star`. To add one, you need its market slug and cinema ID from the feed. Keep the header label to 10 characters so that it fits on a 64x32 display.

## Development

You need [Pixlet](https://github.com/tronbyt/pixlet/releases), Python 3.8 or later, and `make`.

```bash
pixlet serve .    # preview in a browser
make test         # run the tests
make dist         # build the release zip
make clean        # remove dist/
```

The tests run the app in Pixlet against a fake Alamo Drafthouse server, so they need no internet access or Python packages. GitHub Actions runs them on every pull request.

## Releases

`make dist` builds `dist/alamo-showtimes-<version>.zip` with the app, manifest, README, license and preview images at the top level. The version comes from `git describe --tags`.

Pushing a tag runs the tests, then builds the zip and publishes it as a GitHub release:

```bash
git tag v1.0.0
git push origin v1.0.0
```

## License

[Apache License 2.0](LICENSE)
