function renderRelease(container, release) {
  if (typeof release?.version !== "string" || !release.version.trim() ||
      typeof release.size !== "string" || !release.size.trim() ||
      typeof release.sha256 !== "string" || !/^[a-f0-9]{64}$/i.test(release.sha256) ||
      typeof release.url !== "string") {
    return;
  }

  let url;
  try {
    url = new URL(release.url);
  } catch {
    return;
  }
  if (url.protocol !== "https:" || url.username || url.password) {
    return;
  }

  const details = document.createElement("dl");
  details.className = "release-details";
  for (const [label, value] of [
    ["Version", release.version],
    ["Size", release.size],
    ["SHA-256", release.sha256]
  ]) {
    const term = document.createElement("dt");
    term.textContent = label;
    const description = document.createElement("dd");
    if (label === "SHA-256") {
      const checksum = document.createElement("code");
      checksum.textContent = value;
      description.append(checksum);
    } else {
      description.textContent = value;
    }
    details.append(term, description);
  }

  const link = document.createElement("a");
  link.className = "button button-primary release-download";
  link.href = url.href;
  link.textContent = "Download ISO";
  link.setAttribute("aria-label", `Download ${container.parentElement.querySelector("h2").textContent} ISO`);
  container.replaceChildren(details, link);
}

async function loadReleases() {
  let releases;
  try {
    const response = await fetch("releases.json");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    releases = await response.json();
  } catch {
    for (const status of document.querySelectorAll(".availability")) {
      status.textContent = "Download information could not be loaded.";
    }
    return;
  }

  for (const container of document.querySelectorAll("[data-release]")) {
    renderRelease(container, releases?.[container.dataset.release]);
  }
}

loadReleases();
