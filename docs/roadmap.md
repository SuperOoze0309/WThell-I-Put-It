# Roadmap

## Phase 0: Concept
- Define the core use case
- Write the initial README
- Collect example scenarios
- Decide the privacy-first design principles

## Phase 1: Local Prototype
- [x] Attach a manually selected local photo to an observation
- [x] Take a single photo from the browser camera preview
- [x] Capture a synthetic frame and retry its upload through the local API
- [x] Schedule synthetic captures and save pending uploads in a local queue
- [x] Review intermediate synthetic frames after a change to locate a moving marker
- [ ] Accept continuous input from a local camera
- Detect common everyday objects
- Store observations with timestamp and location note
- Search recent object history by text query

## Phase 2: Minimal Demo
- Build a simple local web UI
- Show object timeline
- Answer questions like "Where was my Apple Pencil last seen?"
- Record a short demo video

## Phase 3: Better Memory
- Add multi-camera support
- Improve object tracking
- Add manual correction
- Add local-only database export/import

## Phase 4: Open Source Polish
- Add installation guide
- Add screenshots
- Add contribution guide
- Publish a public release
