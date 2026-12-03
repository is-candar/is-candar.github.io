# CANDAR website

Source of the website of CANDAR, the International Symposium on Computing and Networking, at https://is-candar.github.io/. The old address https://is-candar.org/ forwards here (repository is-candar/is-candar.org).

- `wiki/<year>/pages/` holds the page text of each conference year (DokuWiki syntax). `wiki/<year>/media/` holds its images and attachments.
- `tools/build.py` generates the static site into `docs/`, which GitHub Pages serves.

```
python -I tools/build.py
```
