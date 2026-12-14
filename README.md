# JARVIS NEO 2

Assistant IA qui contrôle ton PC, branché sur Groq (gratuit). Chaque demande passe par l'IA,
qui planifie les tâches complexes en étapes et enchaîne les actions jusqu'à la fin.
App mobile installable sur ton téléphone (même Wi-Fi) qui pilote le PC à distance.

## Installation (Windows, 5 minutes)

1. Installe Python 3.11+ (coche "Add to PATH").
2. Double-clique `install.bat` (installe les dépendances et crée config.json).
3. Ouvre `config.json`, colle ta clé Groq dans `groq_api_key`.
   Clé gratuite en 2 minutes : https://console.groq.com/keys
4. Double-clique `start.bat`.
5. Sur ton PC : http://localhost:8000  (ou double-clique `start_desktop.bat` : tout se lance et l'interface HUD s'ouvre dans sa propre fenêtre, style Iron Man)
   Sur ton téléphone (même Wi-Fi) : http://IP-DE-TON-PC:8000
   (l'IP s'affiche au démarrage du serveur ; "Ajouter à l'écran d'accueil" sur le téléphone = vraie app)

## Ce qu'il sait faire (30+ actions)

- **Apps** : ouvrir/fermer n'importe quelle application, gestionnaire des tâches, tuer un processus
- **Système** : CPU/RAM/disque/batterie, commandes PowerShell, verrouiller/éteindre/redémarrer
- **Écran** : capture d'écran envoyée sur ton téléphone, contrôle souris et clavier
- **Fichiers** : lister, lire, écrire, chercher, créer, supprimer des fichiers et dossiers
- **Web** : recherches, ouvrir des pages, télécharger des fichiers
- **Vision écran** : il REGARDE l'écran (capture envoyée à un modèle de vision), décrit ce qui s'affiche,
  clique sur un élément par son texte (`click_text("bouton Se connecter")`), tape dans un champ,
  envoie des raccourcis clavier (`ctrl+s`, `win+d`...)
- **Auto-apprentissage** : quand un enchaînement marche (raccourci Windows, étapes dans une app),
  il le mémorise avec learn_shortcut et le réutilise pour aller plus vite (recall_shortcuts)
- **Média** : volume, play/pause, piste suivante, notifications Windows
- **Mémoire** : se souvient de ce que tu lui apprends, notes, tâches, rappels avec notification
- **Initiatives** : toutes les 15 min il observe le PC (rappels arrivés, tâches en retard, RAM pleine)
  et agit ou te propose quelque chose. Mode réglable dans l'app : suggest / auto / off

## Sécurité

- Les actions sensibles (suppression, extinction, processus, commandes) demandent une confirmation
  Oui/Non, sur le PC ou sur ton téléphone. Réponds Non et il s'arrête.
- Tâche complexe : il décompose en étapes et tu vois chaque étape en direct dans l'app.

## Mode "auto" (initiatives)

Dans l'app, le mode par défaut est "suggest" (il propose). Tu peux passer en "auto" via
POST /api/mode/auto : là il agit seul, la confirmation reste active pour le sensible.

## L'interface HUD

L'interface reprend le style J.A.R.V.I.S d'Iron Man : fond sombre holographique, panneaux
lumineux, réacteur ARC qui tourne quand l'agent travaille. Sur le PC comme sur le téléphone,
c'est la même page, avec des panneaux latéraux en plus : état du PC en direct, tâches en cours,
raccourcis appris (ce qu'il a appris de lui-même), mémoire. Sur mobile, les panneaux se replient
derrière le bouton ☰. "Ajouter à l'écran d'accueil" sur le téléphone en fait une vraie app.

## Dépannage

- "Pas de clé Groq" : config.json mal rempli.
- Le téléphone ne se connecte pas : même Wi-Fi, et autorise Python dans le pare-feu Windows
  (réseau privé) au premier démarrage.
- Souris/clavier indisponibles : `pip install pyautogui` sur une session avec bureau.


## Fenêtre d'application (sans navigateur)

`start_desktop.bat` ouvre JARVIS dans une vraie fenêtre d'application (pywebview). Si elle n'est pas disponible, il ouvre une fenêtre Edge plein écran sans barre d'adresse. La voix (micro + réponse parlée) marche dans Edge : si le micro est bloqué dans la fenêtre, utilise `start.bat`.

## Parametres (dans l'interface)

Bouton PARAMETRES dans la barre du haut :
- Cle API Groq : colle-la, elle s'enregistre directement dans config.json (affichee masquee ensuite).
- Mode initiatives : OFF / SUGGEST / AUTO.
- Modele : llama-3.3-70b (malin) ou llama-3.1-8b (rapide).

Plus besoin d'editer config.json a la main.

## Jarvis partout (Telegram)

1. Sur Telegram, ouvre @BotFather, envoie `/newbot`, choisis un nom (ex : jarvis_carl_bot) et garde le token.
2. Ouvre PARAMÈTRES dans JARVIS, colle le token, ENREGISTRER : le bot démarre tout seul.
3. Envoie un message texte ou une note vocale au bot depuis n'importe où dans le monde : JARVIS l'exécute sur le PC et te répond. Le PC doit être allumé et connecté.

## Mot d'activation "Jarvis"

Si tu portes ton casque, dis simplement "Jarvis" : il t'écoute, exécute, et répond à voix haute avec une voix neurale française (Corentin, edge-tts). Tout est local et naturel :
- il capte ta phrase et s'arrête tout seul quand tu te tais (détection de voix, plus de durée fixe) ;
- **mode conversation** : pendant 8 s après sa réponse, il enchaîne tes relances SANS redire "Jarvis" ;
- **interruption** : dis "Jarvis" pendant qu'il parle, il se coupe et t'écoute ;
- **muet** : dis "chut", "muet" ou "silence", il baisse la voix jusqu'à ce que tu la réactives dans PARAMÈTRES.

L'écoute est permanente et 100 % locale : dès que tu prononces une phrase qui contient "Jarvis", il la comprend et l'exécute (le modèle "hey Jarvis" sert de détecteur rapide en plus). Le micro du casque est choisi en priorité. Rien ne sort du PC avant qu'une voix soit détectée. L'écoute se coupe dans PARAMÈTRES. Le premier lancement télécharge le petit modèle (~50 Mo).

## Liaison Fo (Wajo)

JARVIS peut déléguer les gros dossiers à Fo, l'assistante de Wajo : sa mémoire longue de toutes
les conversations de Carl, ses recherches approfondies, ses achats et son suivi sur plusieurs jours.
- PARAMÈTRES -> CONNECTER FO : le navigateur s'ouvre, appuie sur Autoriser (OAuth, jetons stockés dans config.json sur ce PC).
- Ensuite, à la voix ou à l'écrit : "Jarvis, demande à Fo de..." et JARVIS transmet le dossier à Fo, puis lit sa réponse.
- Jarvis reste la partie rapide locale (ouvrir des apps, volume, écran). Fo prend le long terme.
- PARAMÈTRES -> Cerveau : tu choisis qui répond. GROQ = rapide, tout en local (et Jarvis peut quand même passer la main à Fo quand un dossier le mérite). FO = chaque message va chez Fo : sa mémoire de toutes les conversations, ses recherches, ses achats.

## Maison connectee (ampoule Wi-Fi)

Jarvis pilote une ampoule Wi-Fi Tuya directement sur le reseau local.
1. Achete une ampoule Wi-Fi Tuya (~10 euros, vendue sous Smart Life / Tuya).
2. Installe-la avec l app Tuya ou Smart Life sur ton telephone.
3. Lance une seule fois : python -m tinytuya wizard (il note l ampoule dans config.json).
4. A la voix : "Jarvis, allume la lumiere", "Jarvis, lumiere rouge a 50 %", "Jarvis, eteins".
Note : la voie Google Home officielle est un SDK mobile avec projet Google Cloud : beaucoup
plus lourd que le controle local direct.

### Et Google Home ?

La meme ampoule peut tourner avec les deux. Si une enceinte Nest / Google Home existe a la maison :
1. Dans l app Google Home : Ajouter, Associer un appareil, choisir Smart Life (ou Tuya).
2. Se connecter avec le compte Smart Life : l ampoule apparait dans Google Home.
3. Du coup "OK Google, allume la lumiere" fonctionne aussi, pendant que Jarvis la pilote en local.
Pas de compte ni de projet Google Cloud a creer pour Jarvis : il garde son controle direct en LAN.

## Modules personnalises (Jarvis qui apprend tout seul)

Jarvis peut CREER lui-meme de nouvelles competences. Dis par exemple : "Jarvis, cree un module dispatcher".
Il ecrit le code dans modules/<nom>.py (une fonction def run(**kw) qui renvoie un texte), le teste, et c'est installe.

Modules livres :
- ecrans : "Jarvis, retiens ma disposition" une fois (fenetres placees comme tu aimes, ex Discord sur le petit ecran, ETS2 sur le grand), puis "Jarvis, remets ma disposition" a chaque session.
- dispatcher (brouillon) : lit la telemetrie ETS2 (port 25555) et calcule la paye au km du job en cours.

Gestion : "Jarvis, liste mes modules", "Jarvis, supprime le module X".
Les modules tournent en local sur ton PC : le code reste dans modules/, tu peux l'ouvrir et le corriger.
Prochaine etape : Jarvis teste lui-meme un module en lancant le jeu et en verifiant le resultat avec sa vision.

## Accéder à Jarvis de n'importe où (Tailscale)

Par défaut l'app marche sur ton Wi-Fi (téléphone et PC sur le même réseau). Pour y accéder de n'importe où (lycée, 4G, vacances), utilise Tailscale : c'est gratuit et ça marche comme un câble entre ton téléphone et ton PC.

1. Sur le PC : `winget install tailscale.tailscale`, puis ouvre Tailscale et connecte-toi avec un compte (Google accepté).
2. Sur le téléphone : installe l'app Tailscale, connecte-toi avec le MÊME compte.
3. Lance Jarvis, ouvre PARAMÈTRES : l'adresse Tailscale s'affiche automatiquement (une adresse en 100.x.x.x).
4. Dans l'app, tape cette adresse une seule fois. C'est réglé : Jarvis répond de partout, tant que le PC est allumé.

## App Android (APK)

`apk/jarvis-neo-2.apk` : l'app mobile qui se connecte à Jarvis sur le PC.

1. Copie l'APK sur ton téléphone et installe-le (autorise « sources inconnues » si demandé).
2. Sur le PC : lance Jarvis. Clique PARAMÈTRES en haut : l'adresse de liaison s'affiche (ex : 192.168.1.42:8000).
3. Sur le téléphone : ouvre l'app, tape l'adresse, SE CONNECTER. Le téléphone et le PC doivent être sur le même Wi-Fi.
4. Windows peut bloquer la première connexion : quand Windows demande, autorise Python sur les réseaux privés (ou pare-feu > autoriser python.exe, entrant, réseaux privés).

L'adresse est retenue : aux lancements suivants l'app ouvre Jarvis directement. Si Jarvis ne répond pas (PC éteint), l'app réaffiche l'écran de liaison.
