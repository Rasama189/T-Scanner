# Design — Carta affumicata

The smoked-paper drum of a seismograph: an opaque soot ground, light traces scratched into it, and one event colour. Chosen 2026-12-01 for the dashboard (Operate mode). Tokens live in `frontend/src/index.css`.

## Palette

| Role | Token | Value |
|---|---|---|
| Ground (with fine grain) | `--soot-0` | `#0b0a09` |
| Panels | `--soot-1` | `#11100e` |
| Inputs, hover | `--soot-2` / `--soot-3` | `#181613` / `#211e1a` |
| Hairline seams | `--seam`, `--seam-2`, `--seam-3` | bone at 8.5 / 15 / 28 % |
| Primary text (bone) | `--bone` | `#ede4d1` |
| Secondary / tertiary | `--bone-2` / `--bone-3` | `#b3a991` / `#8c8371` |
| Long | `--long` (ink `--long-ink`) | `#5cc98a` |
| Short | `--short` (ink `--short-ink`) | `#f05d46` |
| Event (signals, exits, primary action, stylus) | `--sodium` | `#f0b43c` |
| VWAP, replay | `--vwap` | `#8db9da` |

Sodium is reserved for events and the one primary action in a dialog. Long/short colours appear only where direction is meant.

## Type

One family, Archivo (variable, self-hosted in `frontend/public/fonts`), tabular figures everywhere. Base 12 px. Labels are 10.5 px uppercase, tracked 0.08em, at 88 % width. Rank comes from weight, case and width, not from extra sizes. Large readouts (countdown, equity) top out at 17–19 px.

## State is line form

- Signal rows start with a tick mark: double line = new and unseen, solid = active, dashed = history, short = unconfirmed cross.
- Tabs and segmented controls mark the active choice with an underline, not a fill.
- Chart lines: solid = position, dashed = stop, target and pending orders (draggable), dotted = estimated liquidation.

## Signature

- **Drum** (top bar): minute ticks that scroll like seismograph paper, long ticks at each 3-minute close, a sodium stylus at "now", double marks under closes that produced signals, and the countdown.
- **Liquidity heat** glows from soot through ember to sodium and bone, held under 0.7 alpha so candles stay readable.
- New signal rows draw in left to right, like a scratch.

## Motion

150–250 ms, ease-out. Motion only conveys state: new rows, exit flags (three pulses), popovers, drawer. `prefers-reduced-motion` turns it off.
