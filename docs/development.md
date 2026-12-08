# Working on VoiceStreams

How the plugin decides things, how to see what it did, and how to test it. The build steps and
the three source files are described in the comments at the top of each file in `src/`.

## Who plays a person

Each person in the call is played by exactly one of two things: Discord itself, or their own app.

- Discord plays a person until their app has had their audio for 1 second. Then Discord's volume
  for them is set to 0 and their app, which played at volume 0 until then, gets their volume.
- Their app keeps them while no audio arrives and Discord doesn't show them talking (they are
  muted). Nothing is switched.
- If Discord shows them talking while their app gets silence or nothing for a few seconds (about
  4 to 6 s), Discord plays them again and their app goes to 0. The app takes over again as soon
  as it hears them. This check waits 10 s after the app first got audio.
- A person whose app isn't running, has no stream, or can't be told its volume stays with Discord.
- Before an app starts, any other copy with the same exe name is ended: one app per person.

The volume goes from the plugin to each app over a named pipe,
`voicestreams-volume-<Discord pid>-<user id>`, one number (0 to 200) per line.

## The recorder

The per-person audio only flows while Discord's clips recorder runs. The plugin starts it on
Discord's own window (640x480, 15 fps, lowest bitrate), restarts it when the apps report that
audio stands still for 8 s, and keeps it running when you move straight from one call to another.
It usually stalls once right after Discord starts and is restarted a second later.

## The log

Everything goes to Discord's `renderer_js.log` (`%APPDATA%\discord\logs`), tagged `VoiceStreams`:

- `<name>: their app plays them now, Discord is set to 0` and `<name>: Discord plays them now
  (<reason>)`: every switch, both ways.
- `<name>: their app ran out of audio Nx (waited up to N ms for a frame; buffer now N ms; left
  out N ms to catch up)`: a frame came later than the buffer covers. Any length is counted.
- `<name>: Discord's volume for them was N instead of 0`: something else changed it; they may
  have been heard twice for up to 2 s.
- `The recorder isn't taking audio, starting it again`.

The app keeps 60 ms ahead of the sound card, 20 ms more after each run-out up to 160 ms, and
20 ms less after 5 minutes without one. After a late burst it plays up to the buffer plus 200 ms
and leaves the rest out, so the delay never builds up.

## Testing

Rules:

- Never restart Discord or test on it while its owner is using it, unless they said yes to that
  restart or test themselves. Copying a new build into the Vencord folder is fine: it only loads
  at the next full Discord start.
- Whatever can be tested without Discord is tested without it first (below).
- Reading the rings and capturing an app's output is read-only and changes nothing in the call.

Tools in `tools/` (Windows; Python 3 with numpy, and `csc.exe` from .NET Framework 4):

- `replay.py <player.exe>`: feeds the player a made-up ring with stalls of 100 ms to 2.5 s at
  volume 0 and prints what it reports. Checks the run-out counting.
- `pipetest.py <player.exe> <pipe name>` with `pipeserver.js <pipe name>`: sends volumes 0, 50,
  200 over the pipe while the player plays a 5 Hz tone (too low to hear) and prints its output
  level each second. Needs `loopcap.exe` next to it.
- `loopcap.cs`: records what one process sends to the sound card (WASAPI process loopback) to a
  WAV on a real-time line, holes as zeros. Build: `csc /platform:x64 loopcap.cs`.
- `ringrec.py`: records people's rings (the audio as Discord decoded it) to WAV, and CPU and GPU
  load once a second. It writes to disk in its timing loop, so don't read its "late" numbers as
  proof of late audio.
- `analyse.py`: lines a source WAV up with an output WAV and lists where the output is missing
  audio the source has.
- `ringlate.py`: checks whether frames reach the rings late, with no disk writes in the reader
  and a separate disk-speed probe.

To get the player as an exe for these: take the text between the backticks in `src/player.ts`,
save it as `player.cs`, and build it with `csc`.

## Open questions (8 Dec 2026)

- Whether frames reach the rings late when the PC is busy. One recording suggested stalls of up
  to 1.8 s, but the recorder itself may have been held up. The run-out lines in the log answer
  it during the next busy call.
- If they do: lower the recorder's cost further, or give Discord's window process a higher
  priority during calls. Neither has been tried.
- Not done: playing through WASAPI instead of waveOut.
