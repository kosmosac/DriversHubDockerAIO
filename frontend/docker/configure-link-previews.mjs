import fs from "node:fs";


const path = "index.html";
const source = fs.readFileSync(path, "utf8");
const newline = source.includes("\r\n") ? "\r\n" : "\n";
const oldMetadata = [
  '    <meta name="description" content="Official web client by The Drivers Hub Project" />',
  '    <meta property="og:image" content="/api/client/assets/logo">',
  '    <script type="module" src="/src/index.js"></script>',
  '    <title>Drivers Hub</title>',
].join(newline);

if (!source.includes(oldMetadata)) {
  throw new Error("Unsupported frontend metadata markup.");
}

let apiPrefix = "/api";
if (process.env.VITE_USE_MULTIHUB !== "true") {
  const configUrl = new URL(process.env.VITE_CONFIG_URL);
  const suffix = "/client/config/global";
  const pathname = configUrl.pathname.replace(/\/$/, "");
  if (!pathname.endsWith(suffix)) throw new Error("VITE_CONFIG_URL must end with /client/config/global.");
  apiPrefix = pathname.slice(0, -suffix.length);
  if (!/^\/[A-Za-z0-9._~-]+$/.test(apiPrefix)) throw new Error("VITE_CONFIG_URL must contain a single valid API prefix.");
}

const metadata = [
  `    <!--{{httpInclude (printf "${apiPrefix}/client/link-preview%s" (placeholder "http.request.orig_uri.path"))}}-->`,
  '    <script type="module" src="/src/index.js"></script>',
].join(newline);

fs.writeFileSync(path, source.replace(oldMetadata, metadata));

const caddyPath = "/tmp/Caddyfile";
let caddy = fs.readFileSync(caddyPath, "utf8");
if (!caddy.includes("            templates\n            file_server")) {
  const fileServer = "            file_server";
  if (!caddy.includes(fileServer)) throw new Error("Unsupported Caddy SPA handler.");
  caddy = caddy.replace(fileServer, `            templates\n${fileServer}`);
}
fs.writeFileSync(caddyPath, caddy);
console.log(`Configured server-rendered link previews through ${apiPrefix}.`);
