# Threadline wireframe prototypes

Low-fidelity, clickable wireframes for exploring information hierarchy, interaction design and cognitive load before any application code exists. They are throwaway by design and are kept separate from the production app.

## Rules

- Plain HTML, CSS and JavaScript. No backend, build step or dependencies. Open the file directly in a browser.
- Grayscale only. Solid borders are the user's words or committed state; dashed borders are Threadline's proposals.
- Mock data lives in each prototype's `data.js`. Simulated behaviour lives in the prototype's JS file.
- Revisions edit the same prototype in place. A variant is a URL parameter, not a copy of the file.

## Layout

```
prototypes/
  shared/
    wireframe.css   grayscale tokens and components shared by every prototype
    proto.js        URL params, toast, mock event log
  morning-intake/
    index.html      single view with collapsible prototype controls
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
| Scenario | `fits`, `overloaded` (a commitment plus meetings), `offday` (a comparison day) |
| Notes | Design rationale for the current screen |
| Event log | The facts, interpretations and decisions the real system would record |

The same options work as URL parameters, e.g. `index.html?screen=intake&layout=outline&scenario=overloaded`. Add `embed=1` to hide the toolbar.

On the intentions screen, speak or type into the transcript and choose **Submit intentions**. **Speak** uses browser dictation when available. Keyboard dictation and **Try an example** also fill the transcript. You can edit it before submitting.

The graph opens immediately after submission. Intentions appear first, followed by links to yesterday’s work and suggested additions. Reduced motion displays the completed graph immediately. **Add or correct an intention** starts another draft and keeps the submitted work.
