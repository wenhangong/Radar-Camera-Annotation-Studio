# Radar–Camera Annotation Studio

Use Studio to review synchronized image pairs, draw camera and radar boxes, and track the same target across frames. The two views zoom and pan independently. You can group multiple radar returns, keep observations on just one side, and export only the pairs you explicitly confirm.

## Install and start

Use Python 3.10 or later with SQLite support and a current desktop browser. The application uses the Python standard library. No package installation, database server, GPU, or internet connection is required.

1. Place `start_studio.py` and the entire `studio/` directory in a writable folder.
2. Open a terminal in that folder and run the following commands.

```bash
python3 -c "import sqlite3, sys; print(sys.version, sqlite3.sqlite_version)"
python3 start_studio.py
```

3. Open [the training workspace](http://localhost:8798/) in your browser. The demo generates 61 synthetic frame pairs. A new journal opens at frame 0031.

The server listens on `127.0.0.1` only. If you use WSL2, start Studio in WSL and open the localhost address in Windows. Use `--port 8800` to choose another port. Stop a foreground server with Ctrl+C. On WSL or Linux, `--background` starts a detached process and prints its process ID and log location. Restart the server after shutting down WSL.

## Open a dataset

Studio reads exported files in place. Keep your inputs separate from the application code. The optional local M01 example below assumes that you have the private files under `data/m01/`. These files are excluded from Git. The synthetic demo works without them.

```bash
python3 start_studio.py --port 8799 \
  --data-root data/m01 --dataset Turku --voyage voyage1 --member member_01 \
  --matches data/m01/cross_sensor_matches.csv
```

Open [the review workspace](http://localhost:8799/) to resume or [go directly to frame 0377](http://localhost:8799/?frame=0377). This example covers 0347 through 0407. Use your own folder and identifiers for another dataset.

| Option | Purpose |
| --- | --- |
| `--data-root` | Read-only folder containing annotations and timestamps for one member. |
| `--dataset`, `--voyage`, `--member` | Required identifiers for imported data. Keep them stable when resuming work. |
| `--media-root` | Optional folder containing `camera/`. Defaults to the data root. |
| `--matches` | Optional CSV of proposed camera and radar associations. Omit it for manual annotation. |
| `--frames 0347:0407` | Limit the workspace to an inclusive range of four-digit frame keys. Omit it for the complete input. |

### Input files

Both layouts require `camera_annotations.json` and `paired_timestamps.csv` in the data root. In each Label Studio task, `data.global_id` identifies the frame. Use four-digit strings such as `0377` and preserve nanosecond timestamps as text. Each task needs one active submission. Studio accepts axis-aligned camera rectangles in original image coordinates and preserves the submitted percentages and choices.

| Layout | Required media and metadata |
| --- | --- |
| Paired manifest | Put `paired_manifest.csv` and the designated `radar_display_heading_up/` or `radar_original_heading_up/` directory in the data root. Put `camera/` in the media root. |
| Separate manifests | Put `camera_manifest.csv`, `radar_manifest.csv`, `camera/`, and `radar/` in the media root. This layout uses a 1920 × 1080 native radar screen and the recorded affine transform. |

Name each image after its frame key, such as `camera/0377.png`. Radar PNGs must already be heading up. Studio uses the forward and inverse transforms to map coordinates. It does not rotate the images again. The loader checks task and submission IDs, member, filenames, recorder times, dimensions, image hashes, and transforms. Missing files, redirected paths, and inconsistent records stop loading.

The optional suggestions CSV must match the selected frame IDs, image names, task IDs, timestamps, and radar geometry. Each suggestion needs a unique radar region ID, a heading-up rectangle, and all four native corners. A suggested track ID is independent of your shared ID. Source decisions never count as personal confirmations.

## Annotate a frame

1. Select a camera box or its entry in the list. Use **Draw** to add a missing object. Select **Edit** to move a box, resize it with the handles, or change its class.
2. Select an amber radar suggestion and click **Link echo**, or press **R** and draw a radar rectangle. The link starts as pending. Use **Focus** to inspect small returns.
3. For multiple returns on the same target, use **Group echo** or draw another **Component**. **Ungroup** detaches a component. **Cut box** splits a rectangle at a percentage you specify. **Unlink** keeps the radar group as a separate observation.
4. Press **Space** to confirm the selected link. If the evidence is unclear, choose **Uncertain**, **Not observed**, or **Rejected**. You can keep a camera box without a radar link or select **Radar only**.
5. Press **N** to advance. To continue a target, select the camera box, choose its shared ID, and click **Use ID**. An ID can identify only one target per frame. Editing geometry or changing the target returns a confirmed pair to review.

## Keyboard and mouse

Focus a canvas or observation list to use keyboard commands. Open **Shortcuts** to change bindings or restore the defaults. Text fields, dialogs, and input method composition keep their normal behavior.

| Action | Default control |
| --- | --- |
| Select all visible items after filtering | Ctrl+A |
| Toggle an item in the selection | Ctrl+click |
| Confirm eligible selected pairs as one undo step | Space, Enter, or Ctrl+Enter |
| Save and advance without confirming | Ctrl+Space, N, or Right Arrow |
| Previous frame | P or Left Arrow |
| Preview earlier or later frames without editing | J or K, up to 30 frames in either direction |
| Return from preview or cancel the current tool | Esc |
| Draw a camera box or radar box | C or R respectively. B also draws a radar box. |
| Select mode, class, uncertain status, or delete | V, 1–6, U, or Delete |
| Zoom or pan | Mouse wheel or Shift+drag |
| Fit both images, focus the selection, or toggle full screen | 0, G, or F |
| Undo or redo | Ctrl+Z or Ctrl+Shift+Z. Ctrl+Y also redoes an edit. |
| Save the current position | Ctrl+S |

**Space** skips unlinked observations, incomplete groups, and ineligible decisions. The status line explains why. If your operating system intercepts Ctrl+Space, use **Next** or **N**.

## Save, recover, and export

Studio saves completed edits in a local SQLite journal under `data/`. Check the revision beside **Saved**. The snapshot ID depends on the selected dataset, voyage, member, frame set, source content, and suggestions. Changing these can open a different journal. Keep the same inputs and identifiers to resume.

If a write fails, Studio stays on the current frame and retains the unsent operation in browser storage. Use **View draft** to inspect it. After a conflict, choose **Reload latest**, check the latest revision, and explicitly reapply a compatible draft. Repeat stale confirmation and history commands on a fresh selection. Use the same browser profile, hostname, and port for draft recovery. Clearing site data removes unsent drafts. Finish drawing and save open notes before closing the tab.

Select **Export** to download individual files or a ZIP with checksums.

| File | Contents |
| --- | --- |
| `annotation_backup.json` | Versioned state, geometry, source references, review history, and undo stacks. |
| `confirmed_pairs.csv` | One row per confirmed target on a frame, including all radar components and native corners. |
| `review_status.csv` | Current camera observations, detached radar groups, and review decisions. |
| `issues.csv` | Unresolved observations, unused suggestions, and frame warnings. |

To restore, select the JSON backup in **Export** on the matching snapshot. A fresh journal recovers the saved history. Restoring over existing work creates an undoable replacement. Backups exclude media and unsent drafts. Keep the original inputs and store IDs and nanosecond timestamps as text when opening CSV files.

## Test

Run the Python suite from the project root. It uses disposable fixtures and checks maintained text and path names for Han characters. See [AGENTS.md](AGENTS.md) for the English-only development rules.

```bash
python3 -B -m unittest discover -s tests -v
```

Browser tests also need Node.js, Playwright, and Chromium. Install these test dependencies locally if needed.

```bash
npm install --no-save --no-package-lock playwright
npx playwright install chromium
node tests/check_browser.cjs
```

The interaction suite starts its own temporary server and journal. It exercises drawing, shortcuts, review, undo, redo, failed saves, tab conflicts, restarts, and backup recovery. To use an existing browser executable, set `CHROMIUM` to its path.

The read-only display check expects the initial demo on port 8798. Run `node tests/check_display.cjs --demo-only` for the demo. With the optional M01 example also running on port 8799, use `node tests/check_display.cjs` to include the small radar return on frame 0377.

## AI-Assisted Development

The human developer defined the concept and goals for Radar–Camera Annotation Studio, specified its features, and designed the annotation workflow and keyboard controls. The developer chose a local web application with offline storage and set practical criteria for evaluating and refining the editor. These included keeping small radar returns readable, preserving uncertain observations, and preventing accidental confirmations when moving between frames.

The developer worked with OpenAI Codex and ChatGPT on software architecture, implementation, and documentation. AI tools generated a substantial portion of the code. Codex adapted existing components, implemented features such as read-only frame previews and draft recovery, and refactored code to remove external dependencies. It also wrote and ran automated tests, investigated failures, and revised the implementation and documentation based on the results.

One example of this collaboration was the distinction between **Space** and **Ctrl+Space**. The developer specified separate actions for confirming a pair and advancing to the next frame. Codex implemented those controls and tested rapid key sequences, delayed saves, and failed writes in Chromium.

Studio runs without an AI model or online AI service. It can display suggestions imported from a file, but the annotator decides which observations to link and which pairs to confirm.
