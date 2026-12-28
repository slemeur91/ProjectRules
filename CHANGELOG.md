# Changelog

## 0.1.13 (2026-12-28)

- Onglet Projets : l'info-bulle des barres du planning affichait une minute de
  trop à la fin de la plage (« 08:00–20:01 » au lieu de « 08:00–20:00 »).
- Deux plages horaires qui se suivent (« 22:00–23:59 » puis « 00:00–06:59 ») ne
  laissent plus un trou d'une seconde, où une règle moins prioritaire ou un
  autre scénario pouvait l'emporter et envoyer ses commandes.
- Un capteur qui vaut « nan » ou « inf » compte comme illisible : la condition
  n'est pas remplie, même avec NON.
- Une commande perdue pendant qu'une autre règle prend la main est renvoyée. La
  cible, arrivée à l'état demandé par la règle précédente, était mise hors de la
  règle à tort.
- Une cible hors de la règle n'est plus reprise quand elle passe seulement
  devant la valeur attendue : elle doit s'y arrêter.
- Panneau : les heures suivent le « Format de l'heure » du profil Home Assistant
  (24 h ou AM/PM) dans l'éditeur, les barres de temps, l'onglet État et le
  journal. Les champs acceptent « 20:00 » et « 8:00 PM » ; une heure invalide
  est signalée sous le champ et n'est pas enregistrée.
- Les très anciennes conditions « Heure comprise entre » affichent leurs vraies
  heures dans l'éditeur, et non plus 08:00–20:00.
- Un volet, une vanne ou des lames qui s'arrêtent un peu à côté de la position
  demandée (10 % au plus, par exemple 45 % pour 50 %) ne sont plus mis hors de la
  règle : ils sont ensuite suivis depuis leur position réelle.
- Barres de temps : les conditions d'aube, de lever, de coucher et de crépuscule
  y figurent, avec les heures du jour, dans l'éditeur et dans l'onglet Projets.
- Éditeur de règle : « Annuler » et « Enregistrer » sont grisés tant que rien n'a
  changé, et un double clic n'enregistre plus deux fois.
- Sur téléphone, « Exécuter maintenant » n'est plus coupé.
- Actions d'une règle : un nombre écrit avec un point (« 20.5 ») est accepté comme
  « 20,5 ». Il était pris pour une entité inconnue et empêchait d'enregistrer.
- Un nombre démesuré ou un caractère invalide dans le YAML d'une action, d'un
  canal ou d'un fichier importé est refusé. Accepté, il empêchait tout
  enregistrement ensuite.
- Un double clic sur « Ajouter » ou « Dupliquer » ne crée plus deux règles.
- Le nom et l'icône saisis pour un scénario ne sont plus effacés quand on change
  autre chose dans l'onglet.
- Ce qui est modifié pendant l'enregistrement d'une règle reste dans l'éditeur.
- Condition météo sans aucun temps choisi : elle n'est plus toujours remplie avec
  NON.
- Notifications : les grands nombres sont écrits en entier (« 1500000 »).

## 0.1.12 (2026-12-22)

- « Depuis au moins N min » : la durée en cours continue quand on ajoute une
  cible, déplace ou supprime une autre condition, ou déplace une ligne du choix
  du scénario. Changer la condition elle-même la fait toujours repartir.
- Conditions en YAML : un modèle qui parcourt un type d'entité (`states.light`)
  et une condition visant une pièce, un appareil ou une étiquette réagissent
  tout de suite, et non plus dans la minute.
- Les conditions récentes de Home Assistant avec une durée (`for:`) sont
  libérées quand elles ne servent plus.
- Une notification de modification hors de la règle encore en attente est
  envoyée avant un rechargement ou un arrêt de Home Assistant.
- Import : un fichier contenant une règle ou un scénario illisible (sans nom,
  par exemple) est refusé. Cette règle était perdue sans message.
- Suppression d'un scénario : les règles qui ne servent que dans celui-ci, et
  seront donc désactivées, sont annoncées avant de confirmer.
- Panneau : un nom oublié ou un réglage vide ou hors limites est signalé, le
  journal qui n'a pas pu être chargé n'apparaît plus comme vide, et l'aperçu des
  conditions du choix du scénario reprend quand on revient sur le panneau.
- Chaque règle n'est évaluée qu'une fois par calcul, quel que soit son nombre de
  cibles : le calcul est plus rapide.
- Éditeur de règle plus rapide avec beaucoup d'entités : la liste des entités
  proposées est partagée entre les conditions.
- L'échec d'un export ou un fichier d'import illisible s'affiche comme les autres
  messages du panneau, et non plus dans une fenêtre du navigateur.
- Simplification interne du code : enregistrement de l'état en cours, calculs du
  lever et du coucher du soleil, vérification des règles reçues du panneau.

## 0.1.11 (2026-12-21)

- Onglets Règles, Projets et État : le numéro des règles (#1, #2…) n'est plus
  affiché. Les règles restent dans l'ordre de priorité.
- Choix du scénario : les lignes n'ont plus de numéro. La première dont les
  conditions sont remplies l'emporte toujours.

## 0.1.10 (2026-12-21)

- Éditeur de règle : une barre bleue sépare les conditions, les actions et les
  notifications, et leurs titres sont en bleu. Les blocs (conditions, actions,
  notifications) ont un fond plus foncé, qui les détache de l'éditeur.

## 0.1.9 (2026-12-20)

- Onglet Règles : un seul bloc est déplié à la fois, règles indépendantes du
  scénario ou scénario. En déplier un replie le précédent. À l'ouverture, c'est
  le scénario actif.
- Onglet Projets : les règles indépendantes du scénario ont leur carte au-dessus
  des scénarios, avec leur planning et leur interrupteur (le même que dans
  l'onglet Règles).
- Les numéros des règles sont les mêmes dans les onglets Règles, Projets et État.
- Onglet État : les cibles sont regroupées selon leur règle : indépendantes du
  scénario, selon le scénario actif, aucune règle.
- Correction, onglet Projets sur mobile : les boutons d'un scénario pouvaient
  dépasser de l'écran.
- Correction, onglet Règles : le formulaire d'ajout d'une règle reste affiché,
  avec le nom saisi, quand le scénario actif ou le filtre change.

## 0.1.8 (2026-12-20)

- Onglet Règles, partie « Selon le scénario » : les règles sont regroupées par
  scénario. Une règle de plusieurs scénarios apparaît dans chacun d'eux, avec un
  ordre commun. Le bouton d'ajout d'un groupe crée la règle dans ce scénario.
- Les deux listes et chaque scénario se plient et se déplient d'un clic sur leur
  titre. À l'ouverture, seul le scénario actif est déplié.

## 0.1.7 (2026-12-20)

- Onglet Règles : deux listes par projet. Les règles **indépendantes du
  scénario** s'appliquent quel que soit le scénario actif et passent avant les
  autres ; celles **selon le scénario** ne s'appliquent que dans leurs
  scénarios. Le choix se fait dans l'éditeur de la règle, et chaque liste a son
  ordre et son bouton d'ajout. Les règles indépendantes ne sont plus répétées
  dans chaque scénario de l'onglet Projets.
- Conversion automatique de la configuration et des anciens exports : dans un
  projet qui a plusieurs scénarios, les règles en tête de liste qui
  s'appliquent dans tous deviennent indépendantes. L'ordre et la règle qui
  l'emporte ne changent pas, et rien n'est envoyé.
- API WebSocket : `independent` pour `project_rules/rule/add` et
  `project_rules/rule/update`.
- Correction, conditions « Jour de la semaine » et « Météo » : un choix ajouté
  dans une nouvelle condition apparaissait aussi dans les suivantes.
- Correction, condition numérique d'une entité : après l'ajout en YAML d'une
  deuxième limite, le formulaire n'en montrait qu'une et pouvait supprimer
  l'autre.
- Correction, condition d'état d'une entité : une durée écrite comme un modèle
  (`for: {minutes: "{{ … }}"}`) était affichée à 0 dans le formulaire et pouvait
  être effacée. Elle se modifie maintenant en YAML.
- Correction : les modèles des actions avec `{% do %}`, `{% break %}` ou
  `{% continue %}` étaient refusés.
- Correction : une date impossible dans une condition en YAML (`2026-13-45`)
  affiche maintenant l'erreur de saisie.
- Correction, onglet Règles sur mobile : un nom d'entité très long dépassait de
  l'écran.

## 0.1.6 (2026-12-20)

- Export et import au choix (Paramètres › Sauvegarde) : une fenêtre propose la
  configuration générale et chaque projet, tous cochés au départ, avec « Tout
  cocher / décocher ». À l'import, chaque projet est indiqué « nouveau » ou
  « remplace l'existant ». **Les projets décochés ou absents du fichier restent
  tels quels** : l'import du panneau ne supprime plus de projet. Les services
  `export_config` et `import_config` traitent toujours toute la configuration.
- Sans la configuration générale, le fichier ne contient que le nom et le type
  des canaux de notification utilisés, jamais leur destinataire. À l'import, un
  canal déjà présent est utilisé tel quel ; les autres sont créés désactivés,
  « À compléter ».
- Canaux de notification : nouvel interrupteur pour activer ou désactiver
  chaque canal. Un canal désactivé n'envoie rien, sans erreur au journal.
- Les identifiants internes des règles et des scénarios commencent par leur
  projet (`chauffage_rdc__confort`) : le même nom peut servir dans plusieurs
  projets. La configuration et les anciens exports sont convertis
  automatiquement, sans rien envoyer. `set_scenario` accepte encore les anciens
  identifiants, même si un autre projet a depuis un scénario du même nom ;
  l'attribut `scenario_id` de la liste du scénario donne le
  nouveau.
- API WebSocket : `project_rules/export` et `project_rules/import` acceptent
  `projects` et `general`.
- Correction : un projet dont la notification de changement de scénario
  utilisait un canal supprimé ne pouvait plus être renommé, activé ni
  désactivé.

## 0.1.5 (2026-12-17)

- Panneau : nouvel onglet « État », ouvert en premier. Pour chaque projet,
  le scénario actif et depuis quand, puis une ligne par cible : son état
  actuel (et la valeur attendue quand elle diffère), la règle qui la pilote
  (lien vers la règle), son statut (appliquée depuis…, hors de la règle,
  en cours, en échec, sécurité verrouillée, libre) avec les boutons
  Reprendre, Renvoyer et Réarmer. Résumé des statuts en haut, affichage sur
  deux colonnes sur mobile. Les heures « depuis » sont gardées après un
  redémarrage de Home Assistant.
- API WebSocket : `project_rules/target/execute` renvoie les commandes de la
  règle gagnante à une seule cible ; `project_rules/config` donne aussi,
  pour chaque cible, depuis quand sa règle la pilote et, pour une cible hors
  de la règle ou en échec, les valeurs attendues, et pour chaque projet
  depuis quand son scénario est actif.

## 0.1.4 (2026-12-17)

- Notifications des règles : deux nouveaux moments, « Modifié hors de la
  règle » (une cible n'a plus l'état demandé par la règle, quelle qu'en soit
  l'origine) et « Reprise par la règle ». Les cibles modifiées
  en même temps sont réunies dans une seule notification. Nouveaux textes
  `{changes}`, `{state}`, `{expected}`, `{until}` et `{reason}`, avec les
  états traduits par Home Assistant.
- « Pause » et « changement manuel » deviennent « hors de la règle » partout
  (panneau, journal, paramètres, capteur « Cibles hors de la règle »). Les
  identifiants d'entité existants ne changent pas.
- Le mode « Pas de pause » est fusionné avec « Hors de la règle jusqu'au
  changement de règle » : la cible reste suivie, affichée et peut être
  reprise. Les réglages existants sont convertis automatiquement.
- Éditeur de règle : frise de 0 h à 24 h des conditions « Heure comprise
  entre » (une ligne par condition, NON hachuré) et du résultat de la règle,
  avec le résumé en heures et les plages qui se chevauchent signalées en
  orange.
- Corrections :
  - une condition « Heure comprise entre » illisible (heure invalide dans
    un fichier importé) n'est plus remplie quand elle a un NON ;
  - une heure effacée compte pour le début ou la fin de la journée dans le
    planning et la frise, comme pour le moteur ;
  - une règle qui règle une consigne puis éteint la cible ne prend plus la
    cible éteinte pour une modification hors de la règle ;
  - `import_config` trouve un chemin relatif dans `/config/project_rules/`,
    là où `export_config` écrit ; la description du service nommait encore
    le dossier `rules` ;
  - l'absence de l'entité `sun.sun` n'est plus signalée à chaque calcul
    dans le journal de Home Assistant.
- Documentation : page du wiki renommée « Vérification et modifications hors
  de la règle », captures refaites.

## 0.1.3 (2026-12-15)

- Icône et logo de l'intégration (`custom_components/project_rules/brand/`),
  demandés par la validation HACS.
- Documentation : captures du README et du wiki refaites avec le panneau
  actuel ; l'organisation du code cite tous les fichiers.

## 0.1.2 (2026-12-15)

- Nouveau nom : « Project Rules », domaine `project_rules` (dossier
  `custom_components/project_rules/`, services `project_rules.*`, exports dans
  `<config>/project_rules/`). Au premier démarrage, la configuration et le
  journal de l'ancien domaine `rules` sont repris s'ils existent. Dépôt et
  liens GitHub : `slemeur91/ProjectRules` ; fichier exporté par le panneau :
  `project_rules_backup.json`.
- Nouveau projet à partir du moteur de règles de CoverAutomatic 2.4.1, sans
  les fonctions propres aux volets.
- Projets indépendants, chacun avec ses scénarios (un seul actif) et ses
  règles. Une entité ne peut être utilisée que dans un seul projet.
- Un appareil par projet dans Home Assistant : choix du scénario et
  interrupteur.
- Panneau : choix, création, renommage et suppression des projets, règles
  filtrées par projet, scénario et cible.
- Les règles de sécurité sont évaluées dans tous les scénarios de leur projet.
- Plus aucun scénario créé automatiquement à l'installation.
- Actions dans chaque règle (entités, service, données), comme dans Local
  Agenda : services natifs limités à leurs entités, envoyés une fois quand la
  règle commence à l'emporter. Attente des
  cibles indisponibles et 2 nouveaux essais en cas d'erreur.
- Bouton « Exécuter maintenant ».
- Les cibles sont les entités des actions : plus de liste de cibles par projet
  ni d'onglet Cibles. Les anciennes configurations sont converties sans
  rien envoyer au premier calcul.
- Recalcul après 1 seconde au plus au lieu de 10. Les interrupteurs et les
  changements de scénario sont pris en compte tout de suite.
- Dans une règle, les conditions sont placées avant les actions.
- Journal : filtre et colonne « Projet », à la place du filtre par cible.
- Choix automatique du scénario par projet : lignes ordonnées « Si
  conditions → scénario », scénario par défaut, mode Manuel/Automatique. Un
  choix à la main reste actif jusqu'au prochain changement automatique.
- Actions : rien n'est envoyé quand l'entité lue par un modèle est
  indisponible ; la commande part à son retour. Avant, le texte
  « unavailable » était envoyé et, après l'échec, la consigne pouvait ne plus
  jamais être renvoyée.
- Vérification : une consigne arrondie par l'appareil à son pas de réglage, ou
  une lumière dont la transition n'est pas finie, ne met plus la cible en pause.
- Notifications des règles : délai facultatif sur la notification de début,
  envoyée seulement si la règle agit toujours à la fin du délai (par exemple
  pour annoncer qu'une règle « Ne rien faire » bloque depuis 15 minutes). La
  notification de fin part toujours tout de suite. Nouveau texte `{minutes}`.
- Services `import_config` et `export_config` : un échec est signalé à celui qui
  les appelle, avec la raison, au lieu d'être seulement inscrit dans les
  journaux.
- Vérification : une lumière réglée à une luminosité de 0 est attendue éteinte.
- README : section « Installation ».
- Onglet Projets : le scénario actif et les scénarios affichés suivent les
  changements automatiques sans changer d'onglet.
- Notifications : nouveaux types de canaux, « Vocal : enceinte »
  (`tts.speak`, sur une ou plusieurs enceintes), « Vocal : satellite Assist »
  (`assist_satellite.announce`) et « Autre service » (n'importe quel service,
  avec les textes `{title}` et `{message}`). Données supplémentaires en YAML
  pour tous les types. Le formulaire liste les services et les entités
  disponibles, et signale un canal dont la cible n'existe plus.
- Règles : plusieurs notifications par règle, chacune avec ses textes, ses
  moments et une ou plusieurs destinations ; on peut les dupliquer et les
  replier. Une notification sans destination ou sans moment est signalée au
  lieu d'être ignorée. La notification des règles existantes est conservée.
- Notifications : un canal « Entité notify » accepte plusieurs entités, par
  exemple plusieurs destinataires de mail. Si l'une est indisponible, les
  autres reçoivent le message et le journal le signale.
- Notifications : bouton « Tester » sur chaque canal, qui envoie un message
  d'essai et affiche le résultat.
- Notifications : une entité absente ou indisponible est inscrite en échec au
  journal (Home Assistant l'ignore sans erreur).
- Paramètres : passer d'un canal à un autre avec le crayon n'y recopie plus le
  contenu du formulaire ouvert.
- Notifications : canaux définis dans les paramètres (service notify, entité
  notify, script), envoyés au début et/ou à la fin d'une règle et à chaque
  changement de scénario. Chaque envoi est inscrit au journal.
- Actions : une valeur peut être un modèle (`{{ states('input_number.x') }}`),
  calculé à l'envoi ; la commande est renvoyée quand sa valeur change.
- Onglet Projets : planning sur 24 h des règles qui ont des plages
  horaires, en haut de chaque carte, avec l'heure actuelle sur le scénario
  actif.
- Vérification de l'état après l'envoi : une commande perdue est renvoyée
  (2 fois au plus) ; un changement manuel met la cible en pause (durée,
  changement de règle, ou le premier des deux), avec bouton « Reprendre ».
  Réglages dans Paramètres › Automatisation, mode propre à chaque projet
  possible.
- Par projet dans Home Assistant : capteur « Cibles en pause » (nombre, et
  liste en attribut) et bouton « Reprendre ».
- Panneau : les projets sont affichés les uns sous les autres, dépliables ;
  un seul est déplié à la fois (le premier à l'ouverture). Dans l'onglet
  Projets (ex-Scénarios), le choix du scénario vient en premier, replié. Chaque règle
  (ligne et éditeur), chaque projet et chaque carte sont encadrés comme les
  scénarios.
- Les conditions horaires (heures, lever, coucher, aube, crépuscule, avec
  leur décalage), la fin des durées de stabilité et le changement de jour
  sont appliqués à l'instant exact, et non plus jusqu'à 60 s plus tard.
- Les durées de stabilité en cours ne repartent plus de zéro après un
  redémarrage (temps d'arrêt compris) ; une entité pas encore chargée au
  démarrage ne les remet pas à zéro.
- Renommer une règle ne remet plus ses durées de stabilité à zéro.
- Lint : imports triés, « except Exception » justifiés et « noqa » inutiles
  contrôlés (BLE, I, RUF100).
- Panneau : une liste déroulante ouverte (filtres, choix dans une règle…) ne
  se referme plus toute seule quand les règles sont recalculées ; l'onglet
  est mis à jour une fois le champ quitté.
- Actions : les champs numériques du formulaire (température, valeur,
  position, luminosité) acceptent aussi un modèle `{{ … }}`, au lieu de
  passer en YAML. Virgule acceptée comme séparateur décimal ; une valeur hors
  limites ou qui n'est pas un nombre est signalée et bloque l'enregistrement.
- Champs entité des actions (valeur lue dans une entité) et des conditions
  (« L'état est », « Valeur numérique »…) : le nom de l'entité et son état
  actuel s'affichent sous le champ, mis à jour pendant la saisie et quand
  l'état change ; « Entité introuvable » sinon.
- Formulaire de `climate.set_temperature` : champ « Mode » facultatif
  (« Inchangé » par défaut), pour régler température et mode sans passer en
  YAML.
- Champs numériques des actions : on peut saisir simplement une entité
  (`input_number.consigne`) au lieu de `{{ states('input_number.consigne') }}` ;
  les entités numériques sont proposées, une entité inconnue est signalée.
- Éditeur de règle : bouton « Annuler » (abandonne les modifications, avec
  confirmation, et referme la règle) ; « Exécuter maintenant » passe à gauche,
  à l'écart. La flèche des suggestions d'entités est masquée.
- Documentation : wiki tiré du README, une page par sujet, avec des captures
  d'écran du panneau, dont une partie figure aussi dans le README (`images/`).
