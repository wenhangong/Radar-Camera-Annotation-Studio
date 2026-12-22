# Development requirements

## English only

- Use clear, professional American English for all maintained content. This includes source code, identifiers, configuration, comments, docstrings, errors, logs, TODOs, interface text, shortcut help, and export headers.
- Use English names for directories, files, modules, scripts, classes, functions, variables, tests, and fixtures. Write all documentation, examples, synthetic data, and developer instructions in English.
- Keep terminology consistent across the interface, documentation, and tests. Review new text for grammar, clarity, and spelling. Do not hide non-English text in character escapes.
- Preserve third-party licenses, required original notices, attribution, external schema keys, stable data identifiers, and Git history. Do not translate, sanitize, or overwrite user data, annotations, notes, or backups to satisfy a language check.
- Keep private datasets and journals under the ignored `data/` directory. Put maintained examples and synthetic fixtures outside private data directories so the language test checks them.

## Independence and verification

Keep runtime imports local to Studio or the Python standard library. Read user-selected data through the documented input formats. Avoid machine-specific paths, links to other repositories, and external services. Keep the listener on loopback.

Run `python3 -B -m unittest discover -s tests -v` before handing off changes. The language test checks maintained text and path names for Han characters. It cannot verify English grammar or detect every language. Review wording manually as well. If a legal exception is necessary, limit it to the specific original notice.

Run the Chromium checks in the README for browser changes. Use disposable workspaces for edits, recovery tests, and destructive scenarios. Preserve existing journal and snapshot compatibility.
