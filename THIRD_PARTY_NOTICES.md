# Third-party notices

Sciribe includes the following components under their own licences. Each one's licence
text comes with it: in the installed app, beside the component's files (the Python
packages' `*.dist-info` folders, the TeX files' own headers, the fonts' folders).

## citeproc-js

Draws citations in the Word view in the paper's citation style.

- Copyright (c) 2009-2019 Frank Bennett
- Used under the Common Public Attribution License 1.0 (CPAL-1.0), one of the two
  licences it is offered under (CPAL-1.0 or AGPL-3.0). Its licence names no Attribution
  Information (CPAL Exhibit B), so no attribution display is required.
- Included unmodified, bundled into `sciribe/ui/components/dist/index.js`.
- Source code: https://github.com/Juris-M/citeproc-js (npm package `citeproc`).

## Hunspell (hunspell-asm)

Checks spelling in the Word and LaTeX views.

- Hunspell, compiled to WebAssembly by the hunspell-asm package (MIT, Copyright (c) OJ Kwon).
  Hunspell itself is offered under GPL-2.0, LGPL-2.1 or MPL-1.1; used under MPL-1.1.
- Included unmodified, bundled into `sciribe/ui/components/dist/`.
- Source code: https://github.com/kwonoj/hunspell-asm, https://github.com/hunspell/hunspell

## Spelling dictionaries

The dictionaries in `sciribe/assets/dictionaries/`, each with its licence (`LICENSE`) beside it,
from the wooorm/dictionaries collection (https://github.com/wooorm/dictionaries). They are data
files read by Hunspell, included unmodified.

- English (US, UK): SCOWL / Hunspell en_US and en_GB, MIT and BSD.
- German: igerman98, Copyright (C) 1999-2016 Björn Jacke, GPL-2.0 or GPL-3.0.
- French: Dicollecte (Grammalecte), Copyright Olivier R., MPL-2.0.
- Norwegian Bokmål: the Norwegian dictionaries of the Spell-Norwegian project, GPL-2.0.

## Citation Style Language styles and locales

`sciribe/defaults/csl/*.csl` and `sciribe/defaults/csl/locales-*.xml`.

- From the Citation Style Language project: https://github.com/citation-style-language/styles
  and https://github.com/citation-style-language/locales
- Licensed under Creative Commons Attribution-ShareAlike 3.0
  (https://creativecommons.org/licenses/by-sa/3.0/). The authors of each style are named
  in its `<info>` element. Included unmodified.

## pybtex

Reads BibTeX. Copyright (c) 2006-2021 Andrey Golovizin. MIT License.
https://pybtex.org

## pypdf

Reads a PDF's first page to find its DOI or title (Add reference from a PDF).
Copyright (c) 2006-2008 Mathieu Fenniak, and its contributors. BSD 3-Clause License.
https://github.com/py-pdf/pypdf

## python-docx

Writes the Word (.docx) export. Copyright (c) 2013 Steve Canny, https://github.com/scanny.
MIT License. https://github.com/python-openxml/python-docx

## lxml

Used by python-docx to write Word's XML. Copyright (c) 2004 Infrae, and lxml's
contributors. BSD 3-Clause License. https://lxml.de

## latex2mathml

Turns equations into MathML on the way to Word's own maths in the Word export.
Copyright (c) 2019 Ronie Martinez. MIT License. https://github.com/roniemartinez/latex2mathml

## pypdfium2 and PDFium

Draw PDF figures, algorithms and LaTeX blocks as pictures for the Word export.
pypdfium2: Copyright (c) 2021 pypdfium2-team, BSD 3-Clause or Apache License 2.0.
PDFium: Copyright 2014 The PDFium Authors, BSD 3-Clause License, with the licences of
its dependencies shipped in the pypdfium2 package. https://github.com/pypdfium2-team/pypdfium2

## Tectonic and the TeX files

Tectonic makes the preview and the PDF. Copyright (c) 2016-2025 the Tectonic Project.
MIT License. https://tectonic-typesetting.github.io

The installed app comes with the TeX files its built-in templates need, as Tectonic
fetched them from its TeX Live bundle (https://github.com/tectonic-typesetting). Each file
is under its own free licence, named in the file (most often the LaTeX Project Public
License, the GUST Font License, the SIL Open Font License or a GPL with a font
exception). They are included unmodified.

## Fonts

- Latin Modern Roman (`sciribe/assets/fonts/lmroman10-*.otf`): Copyright 2003-2009
  B. Jackowski and J. M. Nowacki (GUST). GUST Font License. https://www.gust.org.pl/projects/e-foundry/latin-modern
- Libertinus Serif (`sciribe/assets/fonts/LibertinusSerif-*.otf`): Copyright 2012-2023
  the Libertinus Project Authors. SIL Open Font License 1.1. https://github.com/alerque/libertinus
- XCharter (`sciribe/assets/fonts/XCharter-*.otf`): based on Bitstream Charter,
  Copyright 1989-1992 Bitstream Inc., released under Bitstream's free licence;
  extensions Copyright 2012-2019 Michael Sharpe. https://ctan.org/pkg/xcharter
- Inter, JetBrains Mono and Source Serif 4 (the app's own text, `@fontsource`): SIL Open
  Font License 1.1. https://rsms.me/inter, https://www.jetbrains.com/lp/mono,
  https://github.com/adobe-fonts/source-serif
- KaTeX's and MathLive's fonts: SIL Open Font License 1.1 and MIT License.

## The Word view, the equations and the PDF viewer (JavaScript)

Bundled into `sciribe/ui/components/dist/`:

- TipTap: Copyright (c) 2025 Tiptap GmbH. MIT License. https://tiptap.dev
- ProseMirror: Copyright (c) 2015-2017 Marijn Haverbeke and others. MIT License. https://prosemirror.net
- KaTeX: Copyright (c) 2013-2020 Khan Academy and other contributors. MIT License. https://katex.org
- MathLive: Copyright (c) 2017-present Arno Gourdol. MIT License. https://mathlive.io
- PDF.js (pdfjs-dist): Copyright Mozilla and its contributors. Apache License 2.0. https://mozilla.github.io/pdf.js
- markdown-it, linkify-it, mdurl, uc.micro, entities, punycode.js: MIT License.
- highlight.js: Copyright (c) 2006 Ivan Sagalaev. BSD 3-Clause License. https://highlightjs.org
- linkifyjs, orderedmap, rope-sequence, w3c-keyname: MIT License.

## Python and its packages

Python 3.12: Copyright (c) 2001 Python Software Foundation. Python Software Foundation
License. https://www.python.org

NiceGUI (the app's interface, with Vue, Quasar, Tailwind and CodeMirror bundled in it):
Copyright (c) 2021 Zauberzeug GmbH. MIT License. https://nicegui.io

pywebview (the app's window): Copyright (c) 2014 Roman Sirokov. BSD 3-Clause License.
https://pywebview.flowrl.com. On Windows it uses Microsoft Edge WebView2 and pythonnet
(MIT License); the installer may install Microsoft's WebView2 runtime under Microsoft's
terms.

Also included, each under its licence: aiofiles (Apache-2.0), aiohappyeyeballs (PSF),
aiohttp (Apache-2.0 and MIT), aiosignal (Apache-2.0), annotated-doc (MIT), annotated-types
(MIT), anyio (MIT), attrs (MIT), bidict (MPL-2.0), bottle (MIT), certifi (MPL-2.0), click
(BSD-3-Clause), clr-loader (MIT), contourpy (BSD-3-Clause), cycler (BSD), docutils (public
domain and BSD-2-Clause), et-xmlfile (MIT), fastapi (MIT), fonttools (MIT), frozenlist
(Apache-2.0), h11 (MIT), httpcore and httpx (BSD-3-Clause), httptools (MIT), idna
(BSD-3-Clause), ifaddr (MIT), itsdangerous (BSD-3-Clause), jaraco.classes, jaraco.context
and jaraco.functools (MIT), jinja2 (BSD-3-Clause), keyring (MIT), kiwisolver (BSD),
latexcodec (MIT), markdown2 (MIT), markupsafe (BSD-3-Clause), matplotlib (PSF-based
Matplotlib License), more-itertools (MIT), multidict (Apache-2.0), numpy (BSD-3-Clause
and others), openpyxl (MIT), packaging (Apache-2.0 or BSD-2-Clause), pillow (MIT-CMU),
platformdirs (MIT), propcache (Apache-2.0), proxy-tools (MIT), pydantic and pydantic-core
(MIT), pygments (BSD-2-Clause), pyobjc (MIT, macOS), pyparsing (MIT), python-dateutil
(BSD-3-Clause), python-dotenv (BSD-3-Clause), python-engineio and python-socketio (MIT),
python-multipart (Apache-2.0), pywin32-ctypes (BSD-3-Clause, Windows), pyyaml (MIT),
ruamel.yaml (MIT), simple-websocket (MIT), starlette (BSD-3-Clause), tinycss2 (BSD),
truststore (MIT), typing-extensions (PSF), typing-inspection (MIT), tzdata (Apache-2.0),
uvicorn (BSD-3-Clause), uvloop (Apache-2.0 and MIT), watchfiles (MIT), webencodings
(BSD), websockets (BSD-3-Clause), wsproto (MIT), yarl (Apache-2.0).

## The installers

The Windows installer is made with Inno Setup: Copyright (c) 1997-2025 Jordan Russell
and Martijn Laan. https://jrsoftware.org
