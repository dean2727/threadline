# Threadline wireframe prototypes

Low-fidelity, clickable wireframes for exploring information hierarchy, interaction design and cognitive load before any application code exists. They are throwaway by design and are kept separate from the production app.

## Rules

- Plain HTML, CSS and JavaScript. No backend, build step or dependencies. Open the file directly in a browser.
- Grayscale only. Solid borders are the user's words or committed state; dashed borders are Threadline's proposals.
- Mock data lives in each prototype's `data.js`. Simulated behaviour lives in the prototype's JS file.
- Revisions edit the same prototype in place. A variant is a URL parameter, not a copy of the file.
- Alternatives are compared side by side in that prototype's `compare.html`.

## Layout

```
prototypes/
  shared/
    wireframe.css   grayscale tokens and components shared by every prototype
    proto.js        URL params, toast, mock event log
  morning-intake/
    index.html      single view with collapsible prototype controls
    compare.html    two variants side by side
    data.js         mock day, yesterday's work, dictation script
    intake.js       screens and simulated behaviour
```

## Morning intake

Open `morning-intake/index.html` (macOS: `open prototypes/morning-intake/index.html`).

Open **Prototype tools** in the header to switch screens, adjust a variant, or inspect the mock event log.

| Control | What it changes |
| --- | --- |
| Screen buttons | Jump to any step: arrival, feedback, intentions, day, dispatch, started |
| Layout | `lanes` (graph with fixed lanes) vs `outline` (indented list) |
| Timing | `twobeat` (Threadline adds suggestions after you stop) vs `live` (while you speak) |
| Scenario | `fits`, `overloaded` (a commitment plus meetings), `offday` (a comparison day) |
| Notes | Design rationale for the current screen |
| Event log | The facts, interpretations and decisions the real system would record |

The same options work as URL parameters, e.g. `index.html?screen=intake&timing=live&layout=outline&scenario=overloaded`. Add `embed=1` to hide the toolbar.

On the intentions screen, press **Simulate voice** to play the scripted dictation, or type your own phrases and press Enter or **Add**. **Review my day** opens the plan. Expand **Intentions and suggestions** to adjust carryover, edit an intention, or inspect the capacity estimate. Typed phrases go through a naive keyword parser, so expect rough edges.
