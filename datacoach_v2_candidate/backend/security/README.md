# Sécurité V2

`TokenIdentityProvider` vérifie des jetons configurés côté serveur, compare
leurs empreintes SHA-256 en temps constant et ne journalise aucune valeur.
L’HTTP utilise `Authorization: Bearer`; le WebSocket lit le cookie
`datacoach_session`. `ProjectAuthorizer` applique les rôles owner/editor/viewer
stockés en base; les viewers ne peuvent pas importer.

`DATACOACH_ACCESS_TOKENS_JSON` est une solution de bootstrap, sans création de
compte ni rotation des jetons. `POST /api/session/websocket` échange le bearer
valide contre un cookie de 30 minutes, `HttpOnly` et `SameSite=Strict`; le flag
`Secure` vient de `DATACOACH_COOKIE_SECURE` et doit être activé en production.
Le WebSocket vérifie aussi son en-tête `Origin` dans
`DATACOACH_ALLOWED_ORIGINS`. Le déploiement doit remplacer ce bootstrap par
l’identité réelle et ne jamais utiliser la liste statique comme système final.
