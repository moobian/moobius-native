# Building & Packaging Moobius as a GNOME 51 Flatpak

## 1. Prerequisites

Install `flatpak` and `flatpak-builder`, then add Flathub and install the **GNOME 51** runtime and SDK:

```bash
flatpak remote-add --if-not-exists --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak install --user -y flathub org.gnome.Platform//51 org.gnome.Sdk//51
```

## 2. Automated Flatpak Build & Install

```bash
chmod +x build-aux/flatpak/build-flatpak.sh
./build-aux/flatpak/build-flatpak.sh
```

## 3. Manual Flatpak Build & Offline Bundle Creation

```bash
flatpak-builder --force-clean --user --install-deps-from=flathub \
  --repo=.flatpak-repo .flatpak-build \
  build-aux/flatpak/io.github.moobius.Player.yml

flatpak build-bundle .flatpak-repo moobius-1.0.0-x86_64.flatpak io.github.moobius.Player
flatpak install --user -y moobius-1.0.0-x86_64.flatpak
flatpak run io.github.moobius.Player
```

## 4. Native Meson Build (Without Flatpak)

```bash
meson setup _build --prefix=/usr/local
meson compile -C _build
sudo meson install -C _build
moobius
```
