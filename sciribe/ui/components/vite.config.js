import { copyFileSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig } from "vite";
import { FONTS, SUBSETS } from "./fonts.config.js";

// Builds one ES module (dist/index.js) that NiceGUI serves under the import name
// "sciribe-components" (see sciribe/ui/components/__init__.py).
export default defineConfig({
  // Libraries written for Node read process.env.NODE_ENV (hunspell-asm's nanoid); the
  // library build leaves it in, and the page has no `process`.
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  build: {
    outDir: "dist",
    emptyOutDir: true,
    sourcemap: true,
    minify: true,
    lib: {
      entry: resolve(import.meta.dirname, "src/index.js"),
      formats: ["es"],
      fileName: () => "index.js",
    },
  },
  plugins: [
    {
      // hunspell-asm (spellcheck, spell.js) and its emscripten-wasm-loader import CommonJS
      // functions (nanoid, the WebAssembly runtime) as namespaces and call them, which fails
      // once bundled: import the functions themselves.
      name: "hunspell-imports",
      transform(code, id) {
        if (!/hunspell-asm|emscripten-wasm-loader/.test(id)) return null;
        const fixed = code
          .replace("import * as nanoid from 'nanoid'", "import nanoid from 'nanoid'")
          .replace("import * as runtime from './lib/node/hunspell'", "import runtime from './lib/node/hunspell'");
        return fixed === code ? null : { code: fixed, map: null };
      },
    },
    {
      name: "copy-fonts",
      writeBundle() {
        // KaTeX's stylesheet and fonts, for maths in AI answers (ai_answer.js).
        const katexFrom = resolve(import.meta.dirname, "node_modules/katex/dist");
        const katexTo = resolve(import.meta.dirname, "dist/katex");
        mkdirSync(resolve(katexTo, "fonts"), { recursive: true });
        copyFileSync(resolve(katexFrom, "katex.min.css"), resolve(katexTo, "katex.min.css"));
        for (const font of readdirSync(resolve(katexFrom, "fonts"))) {
          if (font.endsWith(".woff2")) copyFileSync(resolve(katexFrom, "fonts", font), resolve(katexTo, "fonts", font));
        }
        // MathLive's fonts, for the visual equation editor (equations.js): served locally.
        const mlFrom = resolve(import.meta.dirname, "node_modules/mathlive/fonts");
        const mlTo = resolve(import.meta.dirname, "dist/mathlive/fonts");
        mkdirSync(mlTo, { recursive: true });
        for (const font of readdirSync(mlFrom)) copyFileSync(resolve(mlFrom, font), resolve(mlTo, font));
        const out = resolve(import.meta.dirname, "dist/fonts");
        mkdirSync(out, { recursive: true });
        const faces = [];
        for (const [family, weights] of FONTS) {
          const pkg = resolve(import.meta.dirname, "node_modules/@fontsource", family);
          for (const weight of weights) {
            const css = readFileSync(resolve(pkg, `${weight}.css`), "utf8");
            for (const block of css.split("@font-face").slice(1)) {
              const face = "@font-face" + block.slice(0, block.indexOf("}") + 1);
              const file = face.match(/url\(\.\/files\/([^)]+\.woff2)\)/)[1];
              const subset = file.match(new RegExp(`^${family}-(.+)-\\d+-(normal|italic)\\.woff2$`))[1];
              if (!SUBSETS.includes(subset)) continue;
              copyFileSync(resolve(pkg, "files", file), resolve(out, file));
              faces.push(face.replace(/src:[^;]+;/, `src: url(./${file}) format('woff2');`));
            }
          }
        }
        writeFileSync(resolve(out, "fonts.css"), faces.join("\n"));
      },
    },
    {
      name: "copy-pdf-worker",
      writeBundle() {
        copyFileSync(
          resolve(import.meta.dirname, "node_modules/pdfjs-dist/legacy/build/pdf.worker.min.mjs"),
          resolve(import.meta.dirname, "dist/pdf.worker.min.mjs"),
        );
      },
    },
  ],
});
