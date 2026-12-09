# Heise Security Alerts für Omarchy

[English](README.md)

Das Plugin ruft einen Feed in der Omarchy-Shell ab, auch wenn der Browser geschlossen ist. Bei jedem neuen Eintrag zeigt Omarchy die Überschrift als Desktop-Meldung. **Artikel öffnen** führt zum Beitrag im Standardbrowser.

## Installation

Das Plugin braucht Omarchy 4.6 und mindestens Python 3.10. Für die Installation braucht Git Zugriff auf dieses Repository.

```bash
git clone https://github.com/MarioBinder/mbinder.heise-alerts.git
cd mbinder.heise-alerts
./install.sh
```

Wähle links (**Left**), mittig (**Center**) oder rechts (**Right**) und entscheide, ob das Symbol dort angeheftet werden soll. Ohne Anheften liegt das Symbol im Tray-Menü. Der Installer fügt **Heise Security Alerts** auch zum App-Launcher hinzu.

Für eine Installation ohne Rückfragen gib beide Optionen an, etwa `./install.sh --position right --pin`. Mit `--no-pin` landet das Symbol im Tray-Menü.

## Einstellungen

Ein Linksklick auf das Symbol in der Leiste öffnet die Einstellungen. Ein Rechtsklick zeigt bis zu fünf der neuesten Einträge aus dem eingestellten Feed. Die Liste enthält auch bereits bekannte Einträge und ist bei ausgeschalteten Desktop-Benachrichtigungen verfügbar. Über **Aktualisieren** kannst du den Feed direkt aus der Liste erneut abrufen.

Die Einstellungen lassen sich auch über **Heise Security Alerts** im App-Launcher oder aus dem Terminal öffnen.

```bash
omarchy-shell shell summon mbinder.heise-alerts '{}'
```

- **Desktop-Benachrichtigungen** sind standardmäßig eingeschaltet. Auch bei ausgeschalteten Meldungen läuft der Abruf weiter. Nach dem Einschalten erscheinen wieder Meldungen für Einträge, die der Dienst ab dann neu findet.
- Unter **Feed-Adresse** kannst du Atom- und RSS-2.0-Feeds per HTTPS eintragen. Voreingestellt ist der [Atom-Feed von Heise Security Alerts](https://www.heise.de/security/Alerts/feed.xml).
- Bei **Abrufintervall (Minuten)** sind ganze Minuten von 1 bis 1440 möglich. Standard sind fünf Minuten.

**Speichern** übernimmt die Einstellungen.

Beim ersten erfolgreichen Abruf übernimmt das Plugin die vorhandenen Einträge dieser Adresse als Ausgangspunkt für spätere Meldungen. Wechselst du zu einer früheren Feed-Adresse zurück, kennt das Plugin die dort bereits erfassten Einträge.

Neue Meldungen bleiben offen, bis du sie schließt oder dort **Artikel öffnen** wählst. Omarchy legt mehrere Meldungen in einen Stapel. Im Ruhemodus landen neue Meldungen direkt im Benachrichtigungsverlauf.

## Screenshots

![Hinweis am Leistensymbol mit Linksklick für Einstellungen und Rechtsklick für die neuesten Meldungen](docs/screenshots/bar-tooltip.png)

![Einstellungsfenster mit Feed-Adresse, Schalter für Desktop-Benachrichtigungen und Abrufintervall](docs/screenshots/settings.png)

![Fenster mit den fünf neuesten Artikelüberschriften und Schaltfläche zum Aktualisieren](docs/screenshots/latest-alerts.png)

## Aktualisieren

```bash
omarchy plugin update mbinder.heise-alerts
```

## Entfernen

```bash
omarchy plugin remove mbinder.heise-alerts
rm -f ~/.local/share/applications/mbinder.heise-alerts.desktop
```

## Prüfungen

```bash
python3 -m unittest discover -s tests -v
omarchy plugin validate .
```
