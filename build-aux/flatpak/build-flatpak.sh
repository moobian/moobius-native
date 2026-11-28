#!/usr/bin/env bash
set -euo pipefail

APP_ID="io.github.moobius.Player"
MANIFEST="build-aux/flatpak/${APP_ID}.yml"
BUILD_DIR=".flatpak-build"
REPO_DIR=".flatpak-repo"
BUNDLE_FILE="moobius-1.0.0-x86_64.flatpak"

echo "==> Checking GNOME 50 SDK & Platform..."
if ! flatpak info org.gnome.Sdk//50 >/dev/null 2>&1; then
    echo "Installing org.gnome.Sdk//50 and org.gnome.Platform//50 from Flathub..."
    flatpak remote-add --if-not-exists --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo
    flatpak install --user -y flathub org.gnome.Platform//50 org.gnome.Sdk//50
fi

echo "==> Building Moobius Flatpak..."
flatpak-builder \
    --force-clean \
    --user \
    --install-deps-from=flathub \
    --repo="${REPO_DIR}" \
    "${BUILD_DIR}" \
    "${MANIFEST}"

echo "==> Exporting single-file offline .flatpak bundle..."
flatpak build-bundle "${REPO_DIR}" "${BUNDLE_FILE}" "${APP_ID}"

echo "==> Installing locally for user..."
flatpak install --user --reinstall -y "${BUNDLE_FILE}"

echo ""
echo "Success! Bundle created at: ${BUNDLE_FILE}"
echo "Launch with: flatpak run ${APP_ID}"
