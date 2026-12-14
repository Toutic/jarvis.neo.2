# ROADMAP JARVIS NEO 2

Inspirée du cahier des charges « Black Halo » (5 déc 2026), adaptée à ce qui existe déjà.
Trois règles conservées : gratuit autant que possible, IA locale (Ollama) ou distante (Groq), et pas de fausses fonctionnalités (chaque intégration doit réellement marcher).

## Ce que Jarvis sait déjà faire

- Comprendre le français naturel, tenir une conversation, poser une question quand il ne comprend pas (Groq, gpt-oss-120b, avec secours local Ollama).
- Voix : transcription locale + voix, push-to-talk (F9), mot d'activation « Jarvis » (nécessite une clé Groq), interruption.
- Contrôle à distance complet via Telegram (quand le PC est allumé).
- Outils : ouvrir/fermer des applications, volume, luminosité, captures d'écran, processus, fenêtres Windows, rappels, mémoire, raccourcis appris.
- Mémoire : tâches, mémoire, raccourcis, rappels (onglet MÉMO), serveur `/api/rappels`, `/api/memoire`.
- Modules : Jarvis crée, installe, liste et supprime ses propres modules (modules/).
- Interface : HUD JARVIS style Iron Man, panneau de commande, onglets SYSTÈME / APPS / MÉMO / RAPPELS.
- Pont vers Fo (fo_bridge.py) : les tâches lourdes ou externes passent par Fo.

## Mode sentinelle (14 déc) - FAIT
Webcam (mouvement) : alarme si quelqu'un ENTRE dans la pièce. Armé avec un code secret (appli mobile ou ordre à Jarvis), désactivable UNIQUEMENT par code (jamais à la voix seule) + code de secours généré une seule fois à l'activation. Anti-fausses alertes : calibration du fond, adaptation lente à la lumière, 15 s de grâce à l'armement, 90 s de repos entre alertes, sensibilité faible/normal/haute. Intrusion : alarme sonore + voix + journal, fermeture de toutes les applis (liste système préservée) et verrouillage de la session Windows. 3 codes faux = pause 2 min. Re-armé au redémarrage du serveur. Sans webcam : refus net (pas de fausse fonction). API /api/sentinelle (+/on +/off), outil agent sentinelle, carte dans AUTOMATISATIONS.

## Prochaines étapes, par priorité

1. ✅ **Routines / automatisation** (§5 du cahier) — FAIT : déclencheurs lancement de programme / heure fixe / intervalle, actions sûres, création à la voix ET par formulaire, déclencheur retour de veille dans l'onglet AUTOMATISATIONS, routine ETS2 pré-créée (en pause), arrêt d'urgence. Sécurité durcie : seules les actions autorisées passent, refusées à la création ET à l'exécution. Reste possible : profils de performances.
2. **Contrôle Windows approfondi** (§2) : clics et clavier (pyautogui), gestion des fenêtres (premier plan, redimensionner), tout en demandant confirmation avant toute action destructive. ✅ FAIT 13 déc : glisser-déposer, défilement, taille d'écran, raccourcis validés (liste de touches, 4 max), frappe assainie et plafonnée, coordonnées bornées à l'écran, auto-install pyautogui, et macros multi-étapes (jusqu'à 20 actions écran enchaînées en une passe, arrêt à la première erreur). Les routines ne peuvent pas planifier de clics.
3. **Télémétrie ETS2 + HUD** (§8) : vitesse, régime, camion via la télémétrie réellement installée (branche ets2-companion). Jarvis n'affiche que ce qu'il reçoit vraiment, jamais d'inventé.
4. **Mode créateur** (§9) : contrôle OBS (scènes, enregistrement), préparation du setup de streaming, détection des problèmes audio.
5. **Journal et sécurité** (§13) : historique de chaque action dans un fichier lisible, confirmation avant suppressions ou redémarrage, blocage des commandes dangereuses, jamais d'accès administrateur permanent, arrêt d'urgence qui coupe toutes les automatisations.
6. ✅ **IA locale en secours** (règle 2) — FAIT : Ollama relaie si Groq ne répond pas (conversation sans actions PC en mode local).
7. ✅ **Voix et fiabilité** — FAIT : voix neurale Henri (edge-tts) par défaut avec secours Windows, alerte visible quand elle retombe en voix robotique, erreurs jamais lues à voix haute, modèle par défaut corrigé (gpt-oss-120b, l'ancien llama-3.3 a été fermé par Groq).

## Plus tard (pas maintenant)

- Application mobile dédiée : Telegram couvre déjà le contrôle à distance ; une vraie app mobile est un gros projet pour un gain faible.
- Lab mode (Docker, NAS, serveurs) : rien de tout ça chez toi aujourd'hui.
- Orchestrateur d'agents : c'est déjà le rôle de Fo, pas la peine de le refaire.
- Toujours-à-l'écoute 100 % local hors ligne : le mot d'activation exige aujourd'hui une transcription distante ; à revoir quand une option locale fiable et gratuite existera.

## Identité visuelle

Le HUD reste dans le style Iron Man actuel. Si tu veux la palette Black Halo (noir, rouge, orange, réacteur central), ça se change en quelques lignes de CSS : dis-le-moi et je le fais.
