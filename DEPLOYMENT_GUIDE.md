# Crime Analysis Workbench Deployment Guide

## Prerequisites

- GitHub Desktop or Git command line
- GitHub Pages-enabled repository
- A browser with ArcGIS SDK support
- An ArcGIS Online account authorized to register browser apps
- ArcGIS publishing and storage privileges when testing hosted outputs

## Local test

Serve the repository over localhost with a permitted static HTTP server. Do not open
the HTML through `file://`.

```text
python -m http.server 8080
```

Open `http://localhost:8080/`.

## OAuth registration

Register an OAuth-enabled browser app in ArcGIS Online. Add:

- `http://localhost:8080/oauth-callback.html`
- `https://cdelaney585.github.io/crime-analysis-test/oauth-callback.html`

Set the app's public OAuth client ID in `config.js`. Do not put a client secret,
password, access token, or API key in browser files.

## GitHub Pages

1. On GitHub, open Repository Settings > Pages.
2. Select GitHub Actions as the deployment source.
3. Push to `main` or run the Pages workflow manually.
4. Verify the deployed URL and redirect callbacks.

The workflow requires `pages: write`, `id-token: write`, and read access to the
repository contents.

## Configuration

Update `config.js` for the organization URL and OAuth client ID. The theme is
defined in `styles.css`. Dark mode is the initial mode.

## Hosted output publishing

The app publishes a private hosted feature service under the signed-in user.
Name conflicts are resolved with a timestamp. The prototype uses the REST
create-service and addToDefinition workflow. Verify the resulting item, owner,
schema, sharing, feature count, and map appearance before reuse.

No destructive cleanup is performed automatically.

## Operations

- Review ArcGIS privileges and credit/storage use before publishing.
- Review access and sharing at release.
- Keep test records synthetic.
- Update SDK and Calcite dependencies intentionally and test both themes.
- Use browser and ArcGIS authentication logs only for approved troubleshooting.
