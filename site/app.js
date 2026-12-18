// Lists the current and previous release straight from the GitHub API, so a new release needs no redeploy.
// release.yml keeps only those two on GitHub; this page shows at most two even if more exist.
const REPO = "Harsh28-raj/agentos-core";
const SHOWN_VERSIONS = 2;

// Which installer files belong to which platform. Updater files (.sig, latest.json) are never shown.
const PLATFORMS = [
  { id: "windows", name: "Windows", files: [{ ext: "-setup.exe", label: "Installer (.exe)" }, { ext: ".msi", label: "Installer (.msi)" }] },
  { id: "mac", name: "macOS", files: [{ ext: ".dmg", label: "Disk image (.dmg)" }] },
  { id: "linux", name: "Ubuntu / Linux", files: [{ ext: ".deb", label: "Ubuntu / Debian (.deb)" }, { ext: ".AppImage", label: "AppImage" }] },
];

function detectPlatform() {
  const ua = (navigator.userAgentData?.platform || navigator.platform || navigator.userAgent).toLowerCase();
  if (ua.includes("win")) return "windows";
  if (ua.includes("mac")) return "mac";
  if (ua.includes("linux") || ua.includes("x11")) return "linux";
  return null;
}

function formatSize(bytes) {
  return bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`;
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else node.setAttribute(key, value);
  }
  for (const child of children) node.append(child);
  return node;
}

function assetsFor(release, platform) {
  return platform.files.flatMap(({ ext, label }) =>
    release.assets.filter((a) => a.name.endsWith(ext)).map((asset) => ({ asset, label })));
}

function renderRelease(release, index, mine) {
  const tag = index === 0
    ? el("span", { class: "tag tag-current" }, "CURRENT")
    : el("span", { class: "tag tag-previous" }, "PREVIOUS");
  const date = new Date(release.published_at || release.created_at).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
  const head = el("div", { class: "release-head" },
    el("h3", {}, release.tag_name, tag),
    el("a", { href: release.html_url, class: "hud-label muted" }, `${date} · RELEASE NOTES`));

  const platforms = el("div", { class: "platforms" });
  for (const platform of PLATFORMS) {
    const files = assetsFor(release, platform);
    const list = el("div", { class: "files" });
    if (files.length === 0) list.append(el("p", { class: "empty" }, "Not built for this version."));
    for (const { asset, label } of files) {
      list.append(el("a", { class: index === 0 ? "btn btn-primary btn-small" : "btn btn-ghost btn-small", href: asset.browser_download_url },
        label, el("span", { class: "size" }, formatSize(asset.size))));
    }
    const mineHere = platform.id === mine;
    platforms.append(el("div", { class: mineHere ? "platform mine" : "platform" },
      el("h4", {}, platform.name, mineHere ? el("span", { class: "hud-label" }, "YOUR OS") : ""), list));
  }
  return el("article", { class: "glass-panel release" }, head, platforms);
}

function setPrimaryButton(release, mine) {
  const platform = PLATFORMS.find((p) => p.id === mine);
  const first = platform && assetsFor(release, platform)[0];
  if (!first) return;
  const button = document.getElementById("primary-download");
  button.href = first.asset.browser_download_url;
  button.textContent = `Download for ${platform.name}`;
  document.getElementById("primary-note").textContent = `${release.tag_name} · ${formatSize(first.asset.size)}`;
}

async function loadReleases() {
  const box = document.getElementById("releases");
  const mine = detectPlatform();
  try {
    const response = await fetch(`https://api.github.com/repos/${REPO}/releases?per_page=10`, { headers: { Accept: "application/vnd.github+json" } });
    if (!response.ok) throw new Error(`GitHub answered ${response.status}`);
    const releases = (await response.json())
      .filter((r) => !r.draft && !r.prerelease && r.tag_name.startsWith("v"))
      .slice(0, SHOWN_VERSIONS);
    box.replaceChildren();
    if (releases.length === 0) {
      box.append(el("div", { class: "glass-panel release loading" }, el("p", { class: "hud-label" }, "FIRST RELEASE IS BUILDING — CHECK BACK SOON")));
      return;
    }
    releases.forEach((release, index) => box.append(renderRelease(release, index, mine)));
    setPrimaryButton(releases[0], mine);
  } catch (error) {
    box.replaceChildren(el("div", { class: "glass-panel release error" },
      el("p", {}, "Could not load the releases. "),
      el("a", { href: `https://github.com/${REPO}/releases` }, "Open them on GitHub")));
    console.error(error);
  }
}

document.getElementById("repo-link").href = `https://github.com/${REPO}`;
loadReleases();
