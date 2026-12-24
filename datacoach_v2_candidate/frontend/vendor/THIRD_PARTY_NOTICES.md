# Avis sur les runtimes vendored

- Pyodide 314.0.8, publié par le projet Pyodide, licence MPL-2.0. Les fichiers
  core proviennent du paquet npm officiel `pyodide@314.0.8`; les wheels sont
  servis depuis le canal officiel jsDelivr du projet et vérifiés contre le
  `pyodide-lock.json` correspondant.
- DuckDB-WASM 1.32.0, paquet npm officiel `@duckdb/duckdb-wasm@1.32.0`, licence
MIT. Le module navigateur local est bundlé avec Apache Arrow (Apache-2.0); le
worker MVP et le module WASM MVP sont copiés ici.

Sources : [Pyodide](https://github.com/pyodide/pyodide),
[DuckDB-WASM](https://github.com/duckdb/duckdb-wasm).
