# Home Assistant album-art party mode

A small Home Assistant setup that turns smart lamps into a party light. It
reads the song playing on an Apple TV, pulls accent colors from the album
cover, and cycles the lamps through them. The color-change speed can follow the
track's tempo.

Built with [Home Assistant](https://www.home-assistant.io/) and
[Pyscript](https://github.com/custom-components/pyscript).

## What it does

- Reads the current track from an Apple TV `media_player` entity.
- Gets the cover art for the track (Spotify cover via its public oEmbed
  endpoint, falling back to the Apple TV artwork) and extracts up to five vivid
  accent colors with Pillow.
- Cycles the chosen color-capable lamps through that palette with smooth fades.
  The palette refreshes on every track change.
- Optional BPM sync: looks up the track's tempo and sets the color-change
  interval to a whole number of beats (2-6 s).
- Saves the lamps' state when party mode starts and restores it when it stops,
  or 30 seconds after the music stops.

## Pieces

| Piece | Purpose |
|---|---|
| `pyscript/album_palette.py` | Pyscript services `album_palette` and `track_bpm` |
| `input_boolean.party_mode` | Master on/off switch |
| `input_number.party_color_interval` | Manual color-change interval (s) |
| `input_boolean.party_bpm_sync` | Use the track's BPM for the interval |
| `input_number.party_track_bpm` | Detected BPM of the current track |
| `input_text.party_palette` | Current palette, for display |
| Automation: color cycle | Restart-mode loop over the palette |
| Automation: snapshot and restore | Saves and restores the lamps |

## Setup

1. Install Pyscript (via HACS) and add the integration with "Allow all
   imports" enabled.
2. Put `album_palette.py` in `/config/pyscript/`.
3. Create the helpers listed above, then the two automations.
4. Optional: get a free API key from GetSongBPM and store it in an
   `input_text` helper in password mode.

## Credits

Tempo data is provided by [GetSongBPM](https://getsongbpm.com/).
