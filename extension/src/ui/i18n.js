(function () {
  const STORAGE_KEY = "ui_language";
  const DEFAULT_LANGUAGE = "nl";
  const SUPPORTED = ["nl", "en", "fr"];

  const translations = {
    nl: {
      "options.documentTitle": "Crisperfx StreamStudio - Opties",
      "options.title": "opties",
      "options.extension": "Extensie",
      "options.loading": "Opties laden…",
      "options.interfaceGroup": "Interface",
      "options.interfaceLanguage": "Taal van de interface",
      "options.server": "Server",
      "options.serverUrl": "Server-URL",
      "options.serverPlaceholder": "http://host:poort",
      "options.apiToken": "API-token",
      "options.testServer": "Test server",
      "options.buttonAction": "Knopactie",
      "options.buttonActionLabel": "Wat doet de knop bij een key-regel?",
      "options.copyOnly": "Alleen kopiëren",
      "options.sendOnly": "Alleen verzenden",
      "options.copySend": "Kopiëren + verzenden",
      "options.buttonActionHint": "De knop heet copy, send of copy+send, afhankelijk van deze keuze.",
      "options.youtube": "YouTube",
      "options.defaultResolution": "Standaard resolutie",
      "options.best": "Beste",
      "options.audioOnly": "Alleen audio",
      "options.subtitles": "Ondertiteling",
      "options.subtitlesNone": "Geen",
      "options.subtitlesEmbed": "Insluiten (talen)",
      "options.subtitlesAll": "Alle talen insluiten",
      "options.subtitleLangs": "Ondertiteltalen",
      "options.audio": "Audio",
      "options.audioBest": "Beste audiotrack",
      "options.audioAll": "Alle audiotracks",
      "options.container": "Container",
      "options.youtubeButtonAction": "Knopactie YouTube",
      "options.youtubeHint": "De popup gebruikt deze standaardwaarden. Pas ze per taak aan in de YouTube-wachtrij van de app.",
      "options.streamSelection": "Streamselectie",
      "options.video": "Video (-sv)",
      "options.preset": "Preset",
      "options.trackCount": "Aantal tracks (for)",
      "options.defaultBest": "Standaard (beste)",
      "options.best1": "Beste 1",
      "options.best2": "Beste 2",
      "options.best3": "Beste 3",
      "options.worst1": "Slechtste 1",
      "options.worst2": "Slechtste 2",
      "options.all": "Alle",
      "options.customVideoSelection": "Aangepaste video-selectie",
      "options.audioGroup": "Audio (-sa)",
      "options.none": "Geen",
      "options.forAll": "for=all",
      "options.languages": "Talen",
      "options.custom": "Aangepast",
      "options.original": "Origineel (orig)",
      "options.dutch": "Nederlands (nl|nld)",
      "options.flemish": "Vlaams (nl-BE)",
      "options.english": "Engels (en|eng)",
      "options.extraLangCodes": "Extra taalcodes (bijv. fr, fra of fr-FR)",
      "options.customAudioSelection": "Aangepaste audio-selectie",
      "options.subtitleGroup": "Ondertiteling (-ss)",
      "options.customSubtitleSelection": "Aangepaste ondertitel-selectie",
      "options.trackHint": "Audio en ondertiteling zijn óf <code>for=all</code> óf één of meerdere talen; meerdere talen worden gecombineerd als <code>lang=^nl$|^nld$|^en$|^eng$</code>. Vlaams selecteer je met de Vlaams-checkbox of <code>lang=^nl-BE$:for=best</code>. Twee beste tracks voor Vlaams en Engels: <code>lang=^nl-BE$|^en$:for=best2</code>. Een kale waarde zoals <code>\"nl|en\":for=best2</code> wordt omgezet naar <code>lang=^nl$|^en$:for=best2</code>. Voor unshackle-audio kan <code>orig</code> (originele taal) aangevinkt worden, bijv. <code>lang=^orig$|^en$</code> geeft <code>-al orig,en</code>.",
      "options.save": "Opslaan",
      "options.reset": "Standaardwaarden",
      "options.presetNone": "Geen",
      "options.presetBest": "Beste stream",
      "options.presetCustom": "Aangepast...",
      "options.statusSaved": "Opgeslagen",
      "options.statusDefaults": "Standaardwaarden geladen; vul server en token in",
      "options.statusServerOk": "Server OK",
      "options.statusServerError": "Server reageert, maar meldt een fout",
      "options.statusServerRequired": "Vul een server-URL in",
      "options.statusServerInvalid": "Ongeldige server-URL",
      "options.statusProtocol": "Gebruik http:// of https://",
      "options.statusPermissionDenied": "Host-toestemming geweigerd",
      "options.statusUnreachable": "Server niet bereikbaar: {error}",
      "popup.settings": "Instellingen",
      "popup.enabled": "Ingeschakeld",
      "popup.enabledState": "ingeschakeld",
      "popup.disabledState": "uitgeschakeld",
      "popup.darkMode": "Donkere modus",
      "popup.options": "Opties",
      "popup.optionsTitle": "Server, token, YouTube en knopacties",
      "popup.interfaceLanguage": "Taal",
      "popup.reload": "Herladen",
      "popup.reloadTitle": "Extensie herladen",
      "popup.update": "Bijwerken",
      "popup.updateTitle": "Scripts van GitHub bijwerken",
      "popup.outdated": "update",
      "popup.outdatedTitle": "Er is een nieuwere versie beschikbaar",
      "popup.proxyMode": "Proxy-modus",
      "popup.event": "Event",
      "popup.property": "Property",
      "popup.serviceCert": "Servicecertificaat",
      "popup.serviceCertTitle": "Wanneer de client-id wordt versleuteld",
      "popup.never": "Nooit",
      "popup.whenUsed": "Indien gebruikt",
      "popup.deviceType": "Apparaattype",
      "popup.wvd": "Widevine-apparaat",
      "popup.remoteCdm": "Remote CDM",
      "popup.chooseFile": "Kies bestand",
      "popup.noDevice": "Geen apparaat geladen",
      "popup.chooseRemote": "Kies remote.json",
      "popup.noRemote": "Geen remote CDM geladen",
      "popup.drmStatus": "DRM-status",
      "popup.mediaKeys": "MediaKeys",
      "popup.session": "Sessie",
      "popup.generated": "Gegenereerd",
      "popup.challenge": "Challenge",
      "popup.license": "Licentie",
      "popup.commandOptions": "Commando-opties",
      "popup.packager": "Packager",
      "popup.quotes": "Quotes",
      "popup.saveName": "Opslaannaam",
      "popup.none": "(geen)",
      "popup.title": "titel",
      "popup.url": "url",
      "popup.executableName": "Naam uitvoerbaar bestand",
      "popup.additionalArgs": "Extra argumenten",
      "popup.youtube": "YouTube",
      "popup.netflix": "Netflix",
      "popup.prime": "Prime Video",
      "popup.vrt": "VRT MAX",
      "prime.action": "Verzend Prime Video",
      "prime.titleId": "Prime Video ID",
      "prime.episode": "Aflevering (-w)",
      "prime.sent": "verzonden",
      "prime.noTitle": "geen Prime Video-ID gevonden",
      "prime.serverNotConfigured": "server niet ingesteld",
      "prime.errorPrefix": "fout: {error}",
      "prime.offlinePermission": "offline of geen toestemming: {error}",
      "netflix.action": "Verzend Netflix",
      "netflix.titleId": "Netflix ID",
      "netflix.episode": "Aflevering (-w)",
      "netflix.sent": "verzonden",
      "netflix.noTitle": "geen Netflix-ID gevonden",
      "netflix.serverNotConfigured": "server niet ingesteld",
      "netflix.errorPrefix": "fout: {error}",
      "netflix.offlinePermission": "offline of geen toestemming: {error}",
      "netflix.done": "klaar",
      "prime.saveCookies": "Sla cookies op",
      "netflix.saveCookies": "Sla cookies op",
      "vrt.action": "Verzend VRT MAX",
      "vrt.titleId": "VRT MAX URL",
      "vrt.episode": "Aflevering (-w)",
      "vrt.sent": "verzonden",
      "vrt.noTitle": "geen VRT MAX-URL gevonden",
      "vrt.serverNotConfigured": "server niet ingesteld",
      "vrt.errorPrefix": "fout: {error}",
      "vrt.offlinePermission": "offline of geen toestemming: {error}",
      "vrt.saveCookies": "Sla cookies op",
      "cookies.saved": "cookies opgeslagen ({count})",
      "cookies.empty": "geen cookies gevonden",
      "cookies.wrongSite": "open de juiste site",
      "cookies.serverNotConfigured": "server niet ingesteld",
      "cookies.errorPrefix": "fout: {error}",
      "cookies.offlinePermission": "offline of geen toestemming: {error}",
      "popup.keysTitle": "Sleutels (afgelopen 5 min.)",
      "popup.history": "Geschiedenis",
      "popup.activeVersion": "Actief: {version}",
      "popup.scriptsVersion": "Scripts: {version}",
      "popup.availableVersion": "Beschikbaar: {version}",
      "popup.pssh": "PSSH",
      "popup.keys": "Sleutels",
      "popup.manifest": "Manifest",
      "popup.command": "Commando",
      "popup.noKeys": "geen sleutels vastgelegd",
      "popup.copy": "kopiëren",
      "popup.send": "verzenden",
      "popup.copySend": "kopiëren + verzenden",
      "popup.copied": "gekopieerd",
      "popup.copyFailed": "kopieerfout",
      "popup.serverNotConfigured": "server niet ingesteld",
      "popup.sent": "verzonden",
      "popup.errorPrefix": "fout: {error}",
      "popup.offlinePermission": "offline of geen toestemming: {error}",
      "popup.done": "klaar",
      "popup.unknownVersion": "onbekend",
      "popup.cachedLiveScripts": "Gecachte live scripts: {version}",
      "popup.bundledScripts": "Meegeleverde scripts",
      "popup.updated": "Bijgewerkt {version}",
      "popup.failed": "Mislukt",
      "popup.download": "Downloaden",
      "popup.remove": "Verwijderen",
      "popup.deleteEntry": "Item verwijderen",
      "popup.unknownPage": "(onbekende pagina)",
      "popup.keyCount": "{count} sleutel",
      "popup.keysCount": "{count} sleutels",
      "popup.propertyIncompatible": "Property-proxymodus is niet compatibel met Remote CDM",
      "popup.emeWaiting": "wachtend",
      "popup.emeSuccess": "geslaagd",
      "popup.emeFailed": "mislukt",
      "history.documentTitle": "Crisperfx StreamStudio - Sleutelgeschiedenis",
      "history.title": "Sleutelgeschiedenis",
      "history.entriesStored": "{count} opgeslagen items",
      "history.searchPlaceholder": "Zoek URL, PSSH, kid/key, commando…",
      "history.all": "Alles",
      "history.other": "Overig",
      "history.export": "Exporteren",
      "history.clearAll": "Alles wissen",
      "history.showing": "Toont {shown} van {total}",
      "history.emptyAll": "Er zijn nog geen sleutels vastgelegd.",
      "history.emptySearch": "Geen items gevonden voor je zoekopdracht.",
      "history.confirmClear": "Alle {count} opgeslagen sleutelitems verwijderen?",
      "history.deleteEntry": "Item verwijderen",
      "history.unknownPage": "(onbekende pagina)",
      "history.keyCount": "{count} sleutel",
      "history.keysCount": "{count} sleutels",
      "history.pssh": "PSSH",
      "history.keys": "Sleutels",
      "history.manifest": "Manifest",
      "history.command": "Commando",
      "youtube.openVideo": "Open een YouTube-video om een download voor te bereiden.",
      "youtube.noVideo": "geen YouTube-video",
      "youtube.copied": "gekopieerd",
      "youtube.copyFailed": "kopieerfout",
      "youtube.serverNotConfigured": "server niet ingesteld",
      "youtube.sent": "verzonden",
      "youtube.errorPrefix": "fout: {error}",
      "youtube.offlinePermission": "offline of geen toestemming: {error}",
      "youtube.done": "klaar"
    },
    en: {
      "options.documentTitle": "Crisperfx StreamStudio - Options",
      "options.title": "options",
      "options.extension": "Extension",
      "options.loading": "Loading options…",
      "options.interfaceGroup": "Interface",
      "options.interfaceLanguage": "Interface language",
      "options.server": "Server",
      "options.serverUrl": "Server URL",
      "options.serverPlaceholder": "http://host:port",
      "options.apiToken": "API token",
      "options.testServer": "Test server",
      "options.buttonAction": "Button action",
      "options.buttonActionLabel": "What does the button do for a key row?",
      "options.copyOnly": "Copy only",
      "options.sendOnly": "Send only",
      "options.copySend": "Copy + send",
      "options.buttonActionHint": "The button is labelled copy, send or copy+send, depending on this choice.",
      "options.youtube": "YouTube",
      "options.defaultResolution": "Default resolution",
      "options.best": "Best",
      "options.audioOnly": "Audio only",
      "options.subtitles": "Subtitles",
      "options.subtitlesNone": "None",
      "options.subtitlesEmbed": "Embed (languages)",
      "options.subtitlesAll": "Embed all languages",
      "options.subtitleLangs": "Subtitle languages",
      "options.audio": "Audio",
      "options.audioBest": "Best audio track",
      "options.audioAll": "All audio tracks",
      "options.container": "Container",
      "options.youtubeButtonAction": "YouTube button action",
      "options.youtubeHint": "The popup uses these defaults. Adjust them per job in the app's YouTube queue.",
      "options.streamSelection": "Stream selection",
      "options.video": "Video (-sv)",
      "options.preset": "Preset",
      "options.trackCount": "Number of tracks (for)",
      "options.defaultBest": "Default (best)",
      "options.best1": "Best 1",
      "options.best2": "Best 2",
      "options.best3": "Best 3",
      "options.worst1": "Worst 1",
      "options.worst2": "Worst 2",
      "options.all": "All",
      "options.customVideoSelection": "Custom video selection",
      "options.audioGroup": "Audio (-sa)",
      "options.none": "None",
      "options.forAll": "for=all",
      "options.languages": "Languages",
      "options.custom": "Custom",
      "options.original": "Original (orig)",
      "options.dutch": "Dutch (nl|nld)",
      "options.flemish": "Flemish (nl-BE)",
      "options.english": "English (en|eng)",
      "options.extraLangCodes": "Extra language codes (e.g. fr, fra or fr-FR)",
      "options.customAudioSelection": "Custom audio selection",
      "options.subtitleGroup": "Subtitles (-ss)",
      "options.customSubtitleSelection": "Custom subtitle selection",
      "options.trackHint": "Audio and subtitles are either <code>for=all</code> or one or more languages; multiple languages are combined as <code>lang=^nl$|^nld$|^en$|^eng$</code>. Select Flemish with the Flemish checkbox or <code>lang=^nl-BE$:for=best</code>. Two best tracks for Flemish and English: <code>lang=^nl-BE$|^en$:for=best2</code>. A bare value such as <code>\"nl|en\":for=best2</code> is converted to <code>lang=^nl$|^en$:for=best2</code>. For unshackle audio, <code>orig</code> (original language) can be checked, e.g. <code>lang=^orig$|^en$</code> produces <code>-al orig,en</code>.",
      "options.save": "Save",
      "options.reset": "Defaults",
      "options.presetNone": "None",
      "options.presetBest": "Best stream",
      "options.presetCustom": "Custom...",
      "options.statusSaved": "Saved",
      "options.statusDefaults": "Defaults loaded; fill in server and token",
      "options.statusServerOk": "Server OK",
      "options.statusServerError": "Server responded, but reported an error",
      "options.statusServerRequired": "Enter a server URL",
      "options.statusServerInvalid": "Invalid server URL",
      "options.statusProtocol": "Use http:// or https://",
      "options.statusPermissionDenied": "Host permission denied",
      "options.statusUnreachable": "Server unreachable: {error}",
      "popup.settings": "Settings",
      "popup.enabled": "Enabled",
      "popup.enabledState": "enabled",
      "popup.disabledState": "disabled",
      "popup.darkMode": "Dark mode",
      "popup.options": "Options",
      "popup.optionsTitle": "Server, token, YouTube and button actions",
      "popup.interfaceLanguage": "Language",
      "popup.reload": "Reload",
      "popup.reloadTitle": "Reload extension",
      "popup.update": "Update",
      "popup.updateTitle": "Update scripts from GitHub",
      "popup.outdated": "update",
      "popup.outdatedTitle": "A newer version is available",
      "popup.proxyMode": "Proxy mode",
      "popup.event": "Event",
      "popup.property": "Property",
      "popup.serviceCert": "Service cert",
      "popup.serviceCertTitle": "When to encrypt the client id",
      "popup.never": "Never",
      "popup.whenUsed": "When used",
      "popup.deviceType": "Device Type",
      "popup.wvd": "Widevine Device",
      "popup.remoteCdm": "Remote CDM",
      "popup.chooseFile": "Choose File",
      "popup.noDevice": "No device loaded",
      "popup.chooseRemote": "Choose remote.json",
      "popup.noRemote": "No remote CDM loaded",
      "popup.drmStatus": "DRM Status",
      "popup.mediaKeys": "MediaKeys",
      "popup.session": "Session",
      "popup.generated": "Generated",
      "popup.challenge": "Challenge",
      "popup.license": "License",
      "popup.commandOptions": "Command Options",
      "popup.packager": "Packager",
      "popup.quotes": "Quotes",
      "popup.saveName": "Save name",
      "popup.none": "(none)",
      "popup.title": "title",
      "popup.url": "url",
      "popup.executableName": "Executable name",
      "popup.additionalArgs": "Additional arguments",
      "popup.youtube": "YouTube",
      "popup.netflix": "Netflix",
      "popup.prime": "Prime Video",
      "popup.vrt": "VRT MAX",
      "prime.action": "Send Prime Video",
      "prime.titleId": "Prime Video ID",
      "prime.episode": "Episode (-w)",
      "prime.sent": "sent",
      "prime.noTitle": "no Prime Video ID found",
      "prime.serverNotConfigured": "server not configured",
      "prime.errorPrefix": "error: {error}",
      "prime.offlinePermission": "offline or no permission: {error}",
      "netflix.action": "Send Netflix",
      "netflix.titleId": "Netflix ID",
      "netflix.episode": "Episode (-w)",
      "netflix.sent": "sent",
      "netflix.noTitle": "no Netflix ID found",
      "netflix.serverNotConfigured": "server not configured",
      "netflix.errorPrefix": "error: {error}",
      "netflix.offlinePermission": "offline or no permission: {error}",
      "netflix.done": "done",
      "prime.saveCookies": "Save cookies",
      "netflix.saveCookies": "Save cookies",
      "vrt.action": "Send VRT MAX",
      "vrt.titleId": "VRT MAX URL",
      "vrt.episode": "Episode (-w)",
      "vrt.sent": "sent",
      "vrt.noTitle": "no VRT MAX URL found",
      "vrt.serverNotConfigured": "server not configured",
      "vrt.errorPrefix": "error: {error}",
      "vrt.offlinePermission": "offline or no permission: {error}",
      "vrt.saveCookies": "Save cookies",
      "cookies.saved": "cookies saved ({count})",
      "cookies.empty": "no cookies found",
      "cookies.wrongSite": "open the matching site",
      "cookies.serverNotConfigured": "server not configured",
      "cookies.errorPrefix": "error: {error}",
      "cookies.offlinePermission": "offline or no permission: {error}",
      "popup.keysTitle": "Keys (past 5 min.)",
      "popup.history": "History",
      "popup.activeVersion": "Active: {version}",
      "popup.scriptsVersion": "Scripts: {version}",
      "popup.availableVersion": "Version Available: {version}",
      "popup.pssh": "PSSH",
      "popup.keys": "Keys",
      "popup.manifest": "Manifest",
      "popup.command": "Command",
      "popup.noKeys": "no keys captured",
      "popup.copy": "copy",
      "popup.send": "send",
      "popup.copySend": "copy+send",
      "popup.copied": "copied",
      "popup.copyFailed": "copy failed",
      "popup.serverNotConfigured": "server not configured",
      "popup.sent": "sent",
      "popup.errorPrefix": "error: {error}",
      "popup.offlinePermission": "offline or no permission: {error}",
      "popup.done": "done",
      "popup.unknownVersion": "unknown",
      "popup.cachedLiveScripts": "Cached live scripts: {version}",
      "popup.bundledScripts": "Bundled scripts",
      "popup.updated": "Updated {version}",
      "popup.failed": "Failed",
      "popup.download": "Download",
      "popup.remove": "Remove",
      "popup.deleteEntry": "Delete entry",
      "popup.unknownPage": "(unknown page)",
      "popup.keyCount": "{count} key",
      "popup.keysCount": "{count} keys",
      "popup.propertyIncompatible": "Property proxy mode is incompatible with Remote CDM",
      "popup.emeWaiting": "waiting",
      "popup.emeSuccess": "success",
      "popup.emeFailed": "failed",
      "history.documentTitle": "Crisperfx StreamStudio - Key History",
      "history.title": "Key History",
      "history.entriesStored": "{count} entries stored",
      "history.searchPlaceholder": "Search URL, PSSH, kid/key, command…",
      "history.all": "All",
      "history.other": "Other",
      "history.export": "Export",
      "history.clearAll": "Clear all",
      "history.showing": "Showing {shown} of {total}",
      "history.emptyAll": "No keys have been captured yet.",
      "history.emptySearch": "No entries match your search.",
      "history.confirmClear": "Delete all {count} stored key entries?",
      "history.deleteEntry": "Delete entry",
      "history.unknownPage": "(unknown page)",
      "history.keyCount": "{count} key",
      "history.keysCount": "{count} keys",
      "history.pssh": "PSSH",
      "history.keys": "Keys",
      "history.manifest": "Manifest",
      "history.command": "Command",
      "youtube.openVideo": "Open a YouTube video to prepare a download.",
      "youtube.noVideo": "no YouTube video",
      "youtube.copied": "copied",
      "youtube.copyFailed": "copy failed",
      "youtube.serverNotConfigured": "server not configured",
      "youtube.sent": "sent",
      "youtube.errorPrefix": "error: {error}",
      "youtube.offlinePermission": "offline or no permission: {error}",
      "youtube.done": "done"
    },
    fr: {
      "options.documentTitle": "Crisperfx StreamStudio - Options",
      "options.title": "options",
      "options.extension": "Extension",
      "options.loading": "Chargement des options…",
      "options.interfaceGroup": "Interface",
      "options.interfaceLanguage": "Langue de l’interface",
      "options.server": "Serveur",
      "options.serverUrl": "URL du serveur",
      "options.serverPlaceholder": "http://hôte:port",
      "options.apiToken": "Jeton API",
      "options.testServer": "Tester le serveur",
      "options.buttonAction": "Action du bouton",
      "options.buttonActionLabel": "Que fait le bouton pour une ligne de clé ?",
      "options.copyOnly": "Copier uniquement",
      "options.sendOnly": "Envoyer uniquement",
      "options.copySend": "Copier + envoyer",
      "options.buttonActionHint": "Le bouton affiche copy, send ou copy+send selon ce choix.",
      "options.youtube": "YouTube",
      "options.defaultResolution": "Résolution par défaut",
      "options.best": "Meilleure",
      "options.audioOnly": "Audio uniquement",
      "options.subtitles": "Sous-titres",
      "options.subtitlesNone": "Aucun",
      "options.subtitlesEmbed": "Intégrer (langues)",
      "options.subtitlesAll": "Intégrer toutes les langues",
      "options.subtitleLangs": "Langues des sous-titres",
      "options.audio": "Audio",
      "options.audioBest": "Meilleure piste audio",
      "options.audioAll": "Toutes les pistes audio",
      "options.container": "Conteneur",
      "options.youtubeButtonAction": "Action du bouton YouTube",
      "options.youtubeHint": "La popup utilise ces valeurs par défaut. Modifiez-les par tâche dans la file YouTube de l’application.",
      "options.streamSelection": "Sélection des flux",
      "options.video": "Vidéo (-sv)",
      "options.preset": "Préréglage",
      "options.trackCount": "Nombre de pistes (for)",
      "options.defaultBest": "Par défaut (meilleure)",
      "options.best1": "Meilleure 1",
      "options.best2": "Meilleure 2",
      "options.best3": "Meilleure 3",
      "options.worst1": "Pire 1",
      "options.worst2": "Pire 2",
      "options.all": "Toutes",
      "options.customVideoSelection": "Sélection vidéo personnalisée",
      "options.audioGroup": "Audio (-sa)",
      "options.none": "Aucun",
      "options.forAll": "for=all",
      "options.languages": "Langues",
      "options.custom": "Personnalisé",
      "options.original": "Version originale (orig)",
      "options.dutch": "Néerlandais (nl|nld)",
      "options.flemish": "Flamand (nl-BE)",
      "options.english": "Anglais (en|eng)",
      "options.extraLangCodes": "Codes de langue supplémentaires (ex. fr, fra ou fr-FR)",
      "options.customAudioSelection": "Sélection audio personnalisée",
      "options.subtitleGroup": "Sous-titres (-ss)",
      "options.customSubtitleSelection": "Sélection de sous-titres personnalisée",
      "options.trackHint": "L’audio et les sous-titres sont soit <code>for=all</code>, soit une ou plusieurs langues ; plusieurs langues sont combinées en <code>lang=^nl$|^nld$|^en$|^eng$</code>. Sélectionnez le flamand avec la case Flamand ou <code>lang=^nl-BE$:for=best</code>. Deux meilleures pistes pour le flamand et l’anglais : <code>lang=^nl-BE$|^en$:for=best2</code>. Une valeur brute comme <code>\"nl|en\":for=best2</code> devient <code>lang=^nl$|^en$:for=best2</code>. Pour l’audio unshackle, <code>orig</code> (langue originale) peut être coché, par ex. <code>lang=^orig$|^en$</code> donne <code>-al orig,en</code>.",
      "options.save": "Enregistrer",
      "options.reset": "Valeurs par défaut",
      "options.presetNone": "Aucun",
      "options.presetBest": "Meilleur flux",
      "options.presetCustom": "Personnalisé...",
      "options.statusSaved": "Enregistré",
      "options.statusDefaults": "Valeurs par défaut chargées ; renseignez le serveur et le jeton",
      "options.statusServerOk": "Serveur OK",
      "options.statusServerError": "Le serveur répond, mais signale une erreur",
      "options.statusServerRequired": "Saisissez une URL de serveur",
      "options.statusServerInvalid": "URL de serveur invalide",
      "options.statusProtocol": "Utilisez http:// ou https://",
      "options.statusPermissionDenied": "Autorisation d’hôte refusée",
      "options.statusUnreachable": "Serveur inaccessible : {error}",
      "popup.settings": "Paramètres",
      "popup.enabled": "Activé",
      "popup.enabledState": "activé",
      "popup.disabledState": "désactivé",
      "popup.darkMode": "Mode sombre",
      "popup.options": "Options",
      "popup.optionsTitle": "Serveur, jeton, YouTube et actions des boutons",
      "popup.interfaceLanguage": "Langue",
      "popup.reload": "Recharger",
      "popup.reloadTitle": "Recharger l’extension",
      "popup.update": "Mettre à jour",
      "popup.updateTitle": "Mettre à jour les scripts depuis GitHub",
      "popup.outdated": "mise à jour",
      "popup.outdatedTitle": "Une version plus récente est disponible",
      "popup.proxyMode": "Mode proxy",
      "popup.event": "Événement",
      "popup.property": "Propriété",
      "popup.serviceCert": "Certificat de service",
      "popup.serviceCertTitle": "Quand chiffrer l’identifiant client",
      "popup.never": "Jamais",
      "popup.whenUsed": "Si utilisé",
      "popup.deviceType": "Type d’appareil",
      "popup.wvd": "Appareil Widevine",
      "popup.remoteCdm": "CDM distant",
      "popup.chooseFile": "Choisir un fichier",
      "popup.noDevice": "Aucun appareil chargé",
      "popup.chooseRemote": "Choisir remote.json",
      "popup.noRemote": "Aucun CDM distant chargé",
      "popup.drmStatus": "État DRM",
      "popup.mediaKeys": "MediaKeys",
      "popup.session": "Session",
      "popup.generated": "Généré",
      "popup.challenge": "Défi",
      "popup.license": "Licence",
      "popup.commandOptions": "Options de commande",
      "popup.packager": "Packager",
      "popup.quotes": "Guillemets",
      "popup.saveName": "Nom d’enregistrement",
      "popup.none": "(aucun)",
      "popup.title": "titre",
      "popup.url": "url",
      "popup.executableName": "Nom de l’exécutable",
      "popup.additionalArgs": "Arguments supplémentaires",
      "popup.youtube": "YouTube",
      "popup.netflix": "Netflix",
      "popup.prime": "Prime Video",
      "popup.vrt": "VRT MAX",
      "prime.action": "Envoyer Prime Video",
      "prime.titleId": "ID Prime Video",
      "prime.episode": "Épisode (-w)",
      "prime.sent": "envoyé",
      "prime.noTitle": "aucun ID Prime Video trouvé",
      "prime.serverNotConfigured": "serveur non configuré",
      "prime.errorPrefix": "erreur : {error}",
      "prime.offlinePermission": "hors ligne ou sans autorisation : {error}",
      "netflix.action": "Envoyer Netflix",
      "netflix.titleId": "Netflix ID",
      "netflix.episode": "Épisode (-w)",
      "netflix.sent": "envoyé",
      "netflix.noTitle": "aucun ID Netflix trouvé",
      "netflix.serverNotConfigured": "serveur non configuré",
      "netflix.errorPrefix": "erreur : {error}",
      "netflix.offlinePermission": "hors ligne ou sans autorisation : {error}",
      "netflix.done": "terminé",
      "prime.saveCookies": "Enregistrer les cookies",
      "netflix.saveCookies": "Enregistrer les cookies",
      "vrt.action": "Envoyer VRT MAX",
      "vrt.titleId": "URL VRT MAX",
      "vrt.episode": "Épisode (-w)",
      "vrt.sent": "envoyé",
      "vrt.noTitle": "aucune URL VRT MAX trouvée",
      "vrt.serverNotConfigured": "serveur non configuré",
      "vrt.errorPrefix": "erreur : {error}",
      "vrt.offlinePermission": "hors ligne ou sans autorisation : {error}",
      "vrt.saveCookies": "Enregistrer les cookies",
      "cookies.saved": "cookies enregistrés ({count})",
      "cookies.empty": "aucun cookie trouvé",
      "cookies.wrongSite": "ouvrez le site correspondant",
      "cookies.serverNotConfigured": "serveur non configuré",
      "cookies.errorPrefix": "erreur : {error}",
      "cookies.offlinePermission": "hors ligne ou sans autorisation : {error}",
      "popup.keysTitle": "Clés (5 dernières min.)",
      "popup.history": "Historique",
      "popup.activeVersion": "Actif : {version}",
      "popup.scriptsVersion": "Scripts : {version}",
      "popup.availableVersion": "Version disponible : {version}",
      "popup.pssh": "PSSH",
      "popup.keys": "Clés",
      "popup.manifest": "Manifeste",
      "popup.command": "Commande",
      "popup.noKeys": "aucune clé capturée",
      "popup.copy": "copier",
      "popup.send": "envoyer",
      "popup.copySend": "copier + envoyer",
      "popup.copied": "copié",
      "popup.copyFailed": "échec de copie",
      "popup.serverNotConfigured": "serveur non configuré",
      "popup.sent": "envoyé",
      "popup.errorPrefix": "erreur : {error}",
      "popup.offlinePermission": "hors ligne ou sans autorisation : {error}",
      "popup.done": "terminé",
      "popup.unknownVersion": "inconnu",
      "popup.cachedLiveScripts": "Scripts live en cache : {version}",
      "popup.bundledScripts": "Scripts intégrés",
      "popup.updated": "Mis à jour {version}",
      "popup.failed": "Échec",
      "popup.download": "Télécharger",
      "popup.remove": "Supprimer",
      "popup.deleteEntry": "Supprimer l’entrée",
      "popup.unknownPage": "(page inconnue)",
      "popup.keyCount": "{count} clé",
      "popup.keysCount": "{count} clés",
      "popup.propertyIncompatible": "Le mode proxy Property est incompatible avec le CDM distant",
      "popup.emeWaiting": "en attente",
      "popup.emeSuccess": "réussi",
      "popup.emeFailed": "échec",
      "history.documentTitle": "Crisperfx StreamStudio - Historique des clés",
      "history.title": "Historique des clés",
      "history.entriesStored": "{count} entrées stockées",
      "history.searchPlaceholder": "Rechercher URL, PSSH, kid/key, commande…",
      "history.all": "Tout",
      "history.other": "Autre",
      "history.export": "Exporter",
      "history.clearAll": "Tout effacer",
      "history.showing": "Affichage de {shown} sur {total}",
      "history.emptyAll": "Aucune clé n’a encore été capturée.",
      "history.emptySearch": "Aucune entrée ne correspond à votre recherche.",
      "history.confirmClear": "Supprimer les {count} entrées de clés stockées ?",
      "history.deleteEntry": "Supprimer l’entrée",
      "history.unknownPage": "(page inconnue)",
      "history.keyCount": "{count} clé",
      "history.keysCount": "{count} clés",
      "history.pssh": "PSSH",
      "history.keys": "Clés",
      "history.manifest": "Manifeste",
      "history.command": "Commande",
      "youtube.openVideo": "Ouvrez une vidéo YouTube pour préparer un téléchargement.",
      "youtube.noVideo": "aucune vidéo YouTube",
      "youtube.copied": "copié",
      "youtube.copyFailed": "échec de copie",
      "youtube.serverNotConfigured": "serveur non configuré",
      "youtube.sent": "envoyé",
      "youtube.errorPrefix": "erreur : {error}",
      "youtube.offlinePermission": "hors ligne ou sans autorisation : {error}",
      "youtube.done": "terminé"
    }
  };

  let language = DEFAULT_LANGUAGE;

  function normalize(value) {
    const code = String(value || "").toLowerCase().split("-", 1)[0];
    return translations[code] ? code : DEFAULT_LANGUAGE;
  }

  function readLanguage() {
    return new Promise((resolve) => {
      try {
        if (window.chrome && chrome.storage && chrome.storage.sync) {
          chrome.storage.sync.get(STORAGE_KEY, (values) => {
            const error = chrome.runtime && chrome.runtime.lastError;
            resolve(normalize(!error && values && values[STORAGE_KEY]));
          });
          return;
        }
      } catch (error) {}
      resolve(DEFAULT_LANGUAGE);
    });
  }

  function t(key, vars) {
    let text = (translations[language] && translations[language][key]) || translations[DEFAULT_LANGUAGE][key] || key;
    if (vars) {
      Object.keys(vars).forEach((name) => {
        text = text.split("{" + name + "}").join(vars[name]);
      });
    }
    return text;
  }

  function ssT(key, fallback, vars) {
    if (fallback && typeof fallback === "object") {
      vars = fallback;
      fallback = "";
    }
    let text = t(key, vars);
    if (text === key && fallback) {
      text = String(fallback);
      if (vars && typeof vars === "object") {
        Object.keys(vars).forEach((name) => {
          text = text.split("{" + name + "}").join(vars[name]);
        });
      }
    }
    return text;
  }

  function setText(root, selector, attribute, value) {
    root.querySelectorAll(selector).forEach((element) => {
      if (attribute) element.setAttribute(attribute, value);
      else element.textContent = value;
    });
  }

  function apply(root) {
    const scope = root || document;
    scope.querySelectorAll("[data-i18n]").forEach((element) => {
      element.textContent = t(element.dataset.i18n);
    });
    scope.querySelectorAll("[data-i18n-html]").forEach((element) => {
      element.innerHTML = t(element.dataset.i18nHtml);
    });
    scope.querySelectorAll("[data-i18n-placeholder]").forEach((element) => {
      element.placeholder = t(element.dataset.i18nPlaceholder);
    });
    scope.querySelectorAll("[data-i18n-title]").forEach((element) => {
      element.title = t(element.dataset.i18nTitle);
    });
    scope.querySelectorAll("[data-i18n-aria-label]").forEach((element) => {
      element.setAttribute("aria-label", t(element.dataset.i18nAriaLabel));
    });
    scope.querySelectorAll("[data-i18n-add-label]").forEach((element) => {
      element.dataset.addLabel = t(element.dataset.i18nAddLabel);
    });
    scope.querySelectorAll("[data-i18n-empty]").forEach((element) => {
      element.dataset.empty = t(element.dataset.i18nEmpty);
    });
    if (document.documentElement) document.documentElement.lang = language;
    if (document.title && document.body && document.body.dataset.i18nTitle) {
      document.title = t(document.body.dataset.i18nTitle);
    }
    syncLanguageSelectors();
    window.dispatchEvent(new CustomEvent("languagechange", { detail: { language } }));
  }

  function syncLanguageSelectors() {
    document.querySelectorAll("select[data-ui-language]").forEach((select) => {
      select.value = language;
    });
  }

  function bindLanguageSelectors() {
    document.querySelectorAll("select[data-ui-language]").forEach((select) => {
      select.value = language;
      if (select.dataset.i18nBound) return;
      select.dataset.i18nBound = "1";
      select.addEventListener("change", () => {
        setLanguage(select.value);
      });
    });
  }

  function setLanguage(next) {
    language = normalize(next);
    try {
      if (window.chrome && chrome.storage && chrome.storage.sync) {
        chrome.storage.sync.set({ [STORAGE_KEY]: language });
      }
    } catch (error) {}
    apply(document);
    bindLanguageSelectors();
    return language;
  }

  const ready = readLanguage().then((stored) => {
    language = stored;
    return language;
  });

  function boot() {
    ready.then(() => {
      apply(document);
      bindLanguageSelectors();
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }

  try {
    if (window.chrome && chrome.storage && chrome.storage.onChanged) {
      chrome.storage.onChanged.addListener((changes, area) => {
        if (area !== "sync" || !changes[STORAGE_KEY]) return;
        language = normalize(changes[STORAGE_KEY].newValue);
        apply(document);
        bindLanguageSelectors();
      });
    }
  } catch (error) {}

  window.ssI18n = {
    apply,
    bindLanguageSelectors,
    setLanguage,
    t,
    ready,
    supported: SUPPORTED.slice(),
    get language() {
      return language;
    }
  };
  window.ssT = ssT;
})();
