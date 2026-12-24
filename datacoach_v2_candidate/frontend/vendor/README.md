# Dépendances frontend locales

Les actifs locaux épinglés sont servis sous `pyodide/314.0.8/full/` et
`duckdb/1.32.0/`. Pyodide fournit son runtime, lockfile et les wheels nécessaires
à numpy, pandas, scipy et leurs dépendances. DuckDB-WASM fournit un module ESM
bundlé avec Apache Arrow, le worker MVP et le WASM MVP. Leur installation est reproductible avec
`deployment/install_browser_runtimes.ps1`; le script vérifie les SHA-256 des
wheels du lockfile. En exécution, aucun runtime ni wheel n’est téléchargé d’un
CDN. Ces actifs occupent environ 76 Mo. Les licences sont dans
`THIRD_PARTY_NOTICES.md`.
