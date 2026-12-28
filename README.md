# Project Rules

Intégration Home Assistant : un moteur de règles générique, à adapter à tout
type de besoin.

Pour chaque cible, le moteur détermine quelle règle l'emporte, puis envoie
les commandes de cette règle.

> **Version de développement**, testée avec Home Assistant 2026.9.1. Une règle
> active envoie ses actions dès qu'elle l'emporte : pour en préparer une sans
> rien envoyer, désactivez-la d'abord. Project Rules ne remplace pas un vrai système
> d'alarme.

Le [wiki](https://github.com/slemeur91/ProjectRules/wiki) détaille chaque partie de
l'intégration.

Les captures montrent deux projets de chauffage dans un panneau de test, avec
des états d'entités simulés.

## Installation

Il faut Home Assistant 2026.3.0 ou plus récent.

**Avec HACS** :

1. Dans HACS, ouvrez le menu ⋮ puis **Dépôts personnalisés**.
2. Ajoutez `https://github.com/slemeur91/ProjectRules` avec le type
   **Intégration**.
3. Cherchez « Project Rules », téléchargez-la, puis redémarrez Home Assistant.

**À la main** : copiez le dossier `custom_components/project_rules` du dépôt
dans `<config>/custom_components/`, puis redémarrez Home Assistant.

**Ensuite** :

1. Ouvrez **Paramètres › Appareils et services › Ajouter une intégration** et
   choisissez « Project Rules ». Il n'y a rien à configurer.
2. Ouvrez **Project Rules** dans la barre latérale (visible par les
   administrateurs) et créez un premier projet.

Après une mise à jour, redémarrez Home Assistant puis rechargez la page du
panneau. Pour désinstaller, supprimez d'abord l'intégration dans **Appareils et
services**, puis ses fichiers (avec HACS ou à la main).

## État

![Onglet État : règle et statut de chaque cible, projet par projet](images/etat.png)

L'onglet **État** s'ouvre en premier. Pour chaque projet, il donne le scénario
actif et depuis quand, puis une ligne par cible. Les cibles sont regroupées selon
leur règle : indépendantes du scénario, selon le scénario actif, aucune règle.
Chaque ligne montre :

- son état actuel (consigne et température mesurée d'un thermostat, position
  d'un volet…) et, quand elle diffère, la valeur attendue par sa règle ;
- la règle qui la pilote, avec un lien vers cette règle ;
- son statut : appliquée (depuis combien de temps), hors de la règle (avec
  **Reprendre**), en cours, en échec (avec **Renvoyer**, qui renvoie les
  commandes à cette seule cible), sécurité verrouillée (avec **Réarmer**) ou
  libre (aucune règle).

Un résumé en haut compte les cibles par statut.

## Projets

![Onglet Projets avec deux projets de chauffage et leurs scénarios](images/projets.png)

Un projet (Éclairage, Chauffage…) regroupe des scénarios et des règles. Les
projets sont indépendants les uns des autres.

```text
Projet
├── Scénarios  (un seul actif, toujours)
└── Règles     (indépendantes du scénario, ou selon le scénario)
    └── Actions  (entités, service, données)
```

- **Cibles** : ce sont les entités des actions des règles, sans liste à part.
  Une entité peut servir dans plusieurs règles d'un projet, mais **pas dans un
  autre projet** : l'enregistrement est refusé, même si la règle qui l'utilise
  déjà est désactivée. Elle redevient libre quand plus aucune règle ne
  l'utilise.
- **Scénarios** : leur nom est unique dans le projet. Le scénario actif ne peut
  pas être supprimé : il faut d'abord en activer un autre. En supprimer un
  désactive les règles qui ne servaient que dans celui-ci (elles sont nommées
  avant de confirmer).
- **Règles** : une règle **indépendante du scénario** s'applique quel que soit
  le scénario actif, par exemple le hors-gel ou la commande de la chaudière.
  Les autres s'appliquent seulement dans les scénarios choisis dans leur
  éditeur.
- **Projet coupé** : seules ses règles de sécurité restent évaluées.
- **Renommer** un projet ne change ni son identifiant ni ses `entity_id`.
- **Supprimer** un projet supprime ses règles, ses scénarios et ses entités
  Home Assistant, et libère ses cibles. C'est refusé tant qu'une règle de
  sécurité maintient une de ses cibles.

Dans Home Assistant, chaque projet est un appareil avec une liste pour choisir
le scénario (par exemple `select.eclairage_scenario`), un interrupteur, un
capteur « Cibles hors de la règle » et un bouton « Reprendre » (voir
Vérification et modifications hors de la règle). Les
options de la liste sont les noms des scénarios : en renommer un oblige à
adapter les automatisations qui le choisissent. Le service
`project_rules.set_scenario` accepte aussi l'identifiant du scénario, qui ne change
pas quand on le renomme (attribut `scenario_id` de la liste lorsqu'il est actif).

**Limite** : si un groupe de lumières est une cible d'un projet et qu'une de
ses lampes est une cible d'un autre, les deux projets peuvent agir sur la même
lampe. Leurs identifiants sont différents, donc ce conflit n'est pas détecté.
C'est aussi le cas des scripts, scènes et automatisations choisis comme cibles.

### Planning des scénarios

Chaque carte de l'onglet Projets affiche, au-dessus de ses règles, une
ligne de 0 h à 24 h pour chaque règle qui a une condition d'heure ou de soleil
(aube, lever, coucher, crépuscule, avec les heures du jour), dans l'ordre des
priorités. Une plage plus pâle dépend aussi d'autres
conditions, une plage hachurée est celle d'une règle désactivée dans ce
scénario. Le trait rouge marque l'heure actuelle sur le scénario actif. Les
règles indépendantes du scénario ont leur propre carte, au-dessus des scénarios.

### Frise d'une règle

Dans l'éditeur d'une règle qui a une condition d'heure (« Heure comprise
entre », aube, lever, coucher, crépuscule), une frise de 0 h à 24 h s'affiche
au-dessus des conditions et suit chaque modification :

- une ligne par condition horaire, avec sa plage telle qu'elle est saisie
  (hachurée pour une condition avec NON : elle est remplie en dehors de sa
  plage) ;
- une ligne « Règle » avec le résultat (opérateurs ET / OU, groupes et NON
  compris), plus pâle là où la règle dépend aussi d'autres conditions, et le
  trait rouge de l'heure actuelle ;
- le résumé en heures, par exemple « Active : 00:00–17:59, 23:01–23:59 » pour
  « NON 18:00–23:00 OU NON 08:00–23:00 » (la minute de fin d'une plage en
  fait partie) ;
- les plages qui se chevauchent, en orange sur la frise, sur les conditions
  concernées et dans une phrase d'explication. C'est une simple indication :
  un chevauchement peut être voulu, la règle s'enregistre quand même.

Les conditions de soleil sont dessinées avec les heures du jour, décalage
compris : elles changent un peu chaque jour. L'élévation du soleil et les
conditions natives de Home Assistant n'y figurent pas.

## Moteur

![Liste des règles d'un projet, la règle active encadrée en vert](images/regles.png)

- **Règles** classées par priorité dans chaque projet : pour chaque cible, la
  règle remplie la plus prioritaire l'emporte. Elle peut l'emporter pour
  certaines de ses entités seulement. Les règles indépendantes du scénario
  passent toujours avant celles qui en dépendent ; ces dernières sont regroupées
  par scénario, un seul bloc étant déplié à la fois. Une règle sans action ne s'applique
  à rien.
- **Conditions** en groupes ET/OU, inversables (NON), avec durée de stabilité
  et hystérésis : soleil (élévation), température, heures, aube, lever,
  coucher, crépuscule, état ou valeur d'une entité (son nom et son état actuel
  s'affichent sous le champ), météo, jour, jour ouvré,
  et toute condition native de Home Assistant. Elles peuvent lire n'importe
  quelle entité.
- **Quand les règles sont recalculées** : à chaque changement d'une entité
  lue, toutes les 60 s, et à l'instant précis où une condition d'heure, de
  lever, de coucher, d'aube ou de crépuscule (décalage compris) change, à
  la fin exacte d'une durée de stabilité (« depuis au moins N min »), ainsi
  qu'à minuit. Les conditions natives de Home Assistant sur l'heure restent
  évaluées au plus tard à la minute suivante.
- **Durées de stabilité et redémarrage** : une durée en cours continue après
  un redémarrage, le temps d'arrêt compris. Pendant les 2 minutes de
  démarrage, une entité pas encore disponible ne la remet pas à zéro ; si la
  condition n'est plus remplie ensuite, la durée repart de zéro. Renommer la
  règle ne la remet pas à zéro ; modifier la condition, si. Les durées des
  conditions natives de Home Assistant (« pendant ») repartent, elles, de
  zéro.
- **« Ne rien faire »** : on choisit les entités à laisser telles quelles.
  Quand la règle l'emporte, rien ne leur est envoyé et les suivantes sont
  masquées.
- **Sécurité** : règle évaluée dans tous les scénarios, même si
  l'automatisation ou le projet est coupé. Seul son propre interrupteur la
  désactive. Réarmement manuel en option.

## Actions

![Formulaire d'une action climate.set_temperature avec une température lue dans un input_number](images/actions-formulaire.png)

Comme dans [Local Agenda](https://github.com/slemeur91/local_agenda), chaque
action contient ses **entités**, son **service** et ses **données** :

```text
Règle « Soirée »
├── 1. Salon            → light.turn_on (brightness_pct: 60)
├── 2. Cuisine, Entrée  → light.turn_on (brightness_pct: 10)
└── 3. Mode chauffage   → input_select.select_option (option: Eco)
```

Contrairement à Local Agenda, une action ne peut agir que sur ses entités :
les délais, notifications et conditions ne sont pas possibles.

- Les entités d'une action sont toutes du même type, et le service aussi. Il
  doit déclarer une cible dans Home Assistant (`light.turn_on`, mais pas
  `script.reload` ni `homeassistant.turn_on`).
- Chaque entité reçoit sa propre commande, et seulement si la règle l'emporte
  pour elle. Pour une même entité, les actions sont envoyées dans l'ordre ;
  l'ordre entre des entités différentes n'est pas garanti.
- `entity_id`, `device_id`, `area_id`, `floor_id`, `label_id` et
  `group_members` sont refusés dans les données, à tous les niveaux.
- En YAML, les dates doivent être entre guillemets.
- Formulaire au lieu du YAML pour les services courants : luminosité
  (`light.turn_on`), température et mode facultatif — « Inchangé » par défaut
  — (`climate.set_temperature`), mode (`climate.set_hvac_mode`), position
  (`cover.set_cover_position`), valeur (`number` / `input_number.set_value`)
  et option (`select` / `input_select.select_option`). « Modifier en YAML »
  donne accès aux autres données.
- En bas de l'éditeur : **Annuler** abandonne les modifications (avec
  confirmation) et referme la règle, **Enregistrer** les garde, et
  **Exécuter maintenant**, à gauche, renvoie tout de suite les actions
  enregistrées aux entités pour lesquelles la règle l'emporte.

### Valeurs lues dans une entité

Une valeur des données peut être lue dans une entité au moment de l'envoi.
Dans les champs numériques du formulaire (température, valeur, position,
luminosité), on saisit soit un nombre, soit simplement l'entité, par exemple
`input_number.chauffage_consigne_confort_etage` (les entités `input_number`,
`number` et `sensor` sont proposées). Sous le champ s'affichent le nom de
l'entité et sa valeur actuelle, ou « Entité introuvable ». Elle est enregistrée comme le modèle
`{{ states('input_number.chauffage_consigne_confort_etage') }}`, et un modèle
plus complet peut aussi être saisi dans le champ.

Pour les autres données, le modèle s'écrit en YAML :

```yaml
temperature: "{{ states('input_number.chauffage_consigne_confort_etage') }}"
```

- Il est calculé juste avant chaque envoi. Un texte qui se lit comme un nombre
  devient un nombre (`"20.5"` → `20.5`), comme dans les actions de Home
  Assistant. Le journal montre la valeur envoyée.
- Tant que la même règle l'emporte, Project Rules suit les entités lues par le modèle :
  si la valeur calculée change, les commandes de la règle sont **renvoyées**
  (« Nouvelle valeur, renvoyée » au journal). Une valeur identique ne renvoie
  rien.
- Après un redémarrage ou un import, la valeur du moment sert de point de
  départ : seul un changement ultérieur renvoie les commandes.
- Si l'entité lue est indisponible, inconnue ou absente, **rien n'est envoyé** :
  la cible garde sa dernière valeur, et la commande part au retour de l'entité
  si la valeur a changé ou n'avait pas encore été envoyée.
- Un modèle en erreur (calcul impossible) compte comme un échec de la commande,
  avec les nouveaux essais habituels ; elle est ensuite renvoyée dès que la
  valeur change. Un modèle ne peut pas non plus produire `entity_id` ni les autres clés de cible.

La liste des règles affiche leurs entités, en vert là où la règle l'emporte,
ainsi que les attentes, les échecs et le bouton « Réarmer ».

### Quand elles sont envoyées

Les commandes sont envoyées **une fois** à une entité, quand la règle commence
à l'emporter pour elle.

| Situation | Résultat |
| --- | --- |
| Une autre règle l'emporte | Ses commandes sont envoyées, même si elles sont identiques |
| La même règle continue de l'emporter | Rien, sauf si la vérification trouve la commande perdue (voir plus bas) ; une modification hors de la règle laisse la cible hors de la règle |
| Plus aucune règle ne s'applique | Rien : la cible reste dans son état |
| La règle s'applique de nouveau | Ses commandes sont renvoyées |
| Le service ou les données d'une action changent | Rien ; « Exécuter maintenant » envoie la version enregistrée. Une action avec modèle est renvoyée si sa valeur calculée change |
| Une entité lue par un modèle change de valeur | Les commandes de la règle qui l'emporte sont renvoyées |
| Une entité est ajoutée à la règle qui l'emporte | Les actions sont envoyées à cette entité seulement |
| Une entité est retirée de la règle qui l'emporte | La règle suivante qui l'emporte pour elle envoie ses actions, s'il y en a une |
| Redémarrage ou rechargement | Attente de 2 minutes, puis envoi seulement si la règle a changé ou si l'envoi n'était pas terminé (il reprend alors du début) |
| Import | Rien pour les projets importés : les règles qui l'emportent au premier calcul qui suit servent de point de départ |

Pour revenir à un état précis, ajoutez en bas de la liste une règle **sans
condition, avec les actions voulues**. Elle ne s'applique pas quand le projet est coupé.

Les changements d'entités sont regroupés : deux calculs sont espacés d'au moins
1 seconde, donc un changement plus bref peut passer inaperçu. Les interrupteurs
et les changements de scénario sont pris en compte tout de suite.

### Échecs

- **Cible indisponible** : la commande part à son retour, si la même règle
  l'emporte encore. Les règles sont réévaluées juste avant l'envoi.
- **Erreur, ou pas de réponse après 30 secondes** : la suite s'arrête. Project Rules
  réessaie 2 fois, à 1 minute d'intervalle, à partir de la commande qui a
  échoué, puis abandonne. Après 30 secondes sans réponse, la commande peut
  quand même avoir pris effet. L'erreur est affichée dans la règle et le
  journal.
- **Autre règle pendant l'envoi** : la commande en cours se termine (elle peut
  déjà avoir pris effet) et les suivantes sont abandonnées. Les commandes d'une
  même cible ne se chevauchent pas, mais les nouvelles peuvent attendre
  jusqu'à 30 secondes.
- **Commandes modifiées pendant l'attente ou un nouvel essai** : c'est la
  nouvelle version qui est envoyée, depuis le début.
- Si Home Assistant ne signale pas d'erreur, Project Rules ne peut pas savoir que
  l'appareil n'a pas réagi.
- **Sécurité** : même maintenue par un réarmement manuel, une règle de sécurité
  ne renvoie pas ses commandes après une modification hors de la règle.

### Vérification et modifications hors de la règle

![Règle avec une cible hors de la règle et le bouton Reprendre](images/regle-hors-de-la-regle.png)

Réglages dans **Paramètres › Automatisation**. Après l'envoi, Project Rules attend le
délai de vérification (60 s par défaut) puis compare l'état de la cible avec
ce que les commandes devaient donner :

| Constat | Résultat |
| --- | --- |
| État attendu | Rien. La cible reste suivie |
| Rien n'a bougé depuis l'envoi | Commande perdue : renvoyée, 2 fois au plus, puis « état jamais confirmé » |
| Autre valeur | Modifiée hors de la règle : la cible est laissée hors de la règle |
| Retour d'« indisponible » dans un autre état | Commandes renvoyées |
| Changement plus tard, alors que l'état avait été confirmé | Modifiée hors de la règle |

« Hors de la règle » veut dire que la cible n'a plus l'état demandé par la
règle, qu'elle ait été changée à la main ou par une autre automatisation :
Project Rules ne sait pas qui l'a changée. Une valeur arrondie au pas de
l'appareil (19,3 °C affiché 19,5 °C) n'est pas une modification. Une lumière
avec une `transition` est vérifiée après la fin de celle-ci.

Tant que la cible est hors de la règle, la règle gagnante est suivie sans
rien lui envoyer ; la règle elle-même continue d'agir sur ses autres cibles.
La règle reprend la cible, selon le mode choisi (par défaut le premier des
deux : 60 min ou changement de règle) :

- à la fin de la durée, ou quand une autre règle l'emporte ;
- quand la cible revient d'elle-même à l'état attendu (rien n'est envoyé) ;
- quand une règle de sécurité l'emporte (elle agit tout de suite) ;
- avec le bouton **Reprendre** de la règle, ou « Exécuter maintenant » ;
- avec le bouton **Reprendre** de l'appareil du projet dans Home Assistant
  (par exemple `button.chauffage_rdc_reprendre`), qui reprend toutes les
  cibles hors de la règle du projet. Il est refusé pendant les 2 minutes de
  démarrage.

Le capteur **Cibles hors de la règle** du projet (par exemple
`sensor.chauffage_rdc_cibles_hors_de_la_regle`) donne leur nombre. Son
attribut `targets` les liste : `entity_id`, `name`, `rule`, `mode` et `until`
(heure de reprise en UTC, vide quand la cible attend le changement de
règle). Il permet de les afficher sur un tableau de bord ou de déclencher une
automatisation. Une installation existante garde son
identifiant d'entité (`…_cibles_en_pause`) ; seul le nom affiché change.

La règle qui l'emporte alors est appliquée. Une modification contre une règle
de sécurité est seulement respectée, jusqu'au changement de règle. Chaque
projet peut choisir son propre mode (onglet Projets, « Modifications hors de
la règle »). L'ancien mode « Pas de pause » est devenu « Hors de la règle
jusqu'au changement de règle ».

Seuls les services connus sont vérifiés : thermostats (consigne, mode),
lumières (allumage, luminosité), interrupteurs et entrées booléennes,
volets et vannes (ouverture, position), listes, nombres, textes, serrures,
ventilateurs, humidificateurs. Les autres services (scripts, notifications…)
ne sont jamais vérifiés. Un volet ou une vanne encore en
mouvement est vérifié quand il s'arrête. Pour un appareil sur pile, réglez
le délai (jusqu'à 3600 s) au-delà de son intervalle de réveil, sinon la
commande peut être renvoyée inutilement. Une cible hors de la règle le reste
après un redémarrage (si l'heure de reprise est passée, elle est reprise
après les 2 minutes de démarrage) ; un import efface cet état.


## Choix automatique du scénario

![Choix automatique du scénario d'un projet](images/choix-scenario.png)

Chaque projet a un mode **Manuel** (par défaut) ou **Automatique**, réglé dans
l'onglet Projets, carte « Choix du scénario ». En automatique, une liste
ordonnée de lignes « Si conditions → scénario » choisit le scénario :

- la **première ligne** dont les conditions sont remplies l'emporte (une ligne
  sans condition est toujours remplie) ;
- sinon, le **scénario par défaut** s'applique, ou le scénario actuel est
  gardé si aucun n'est choisi ;
- les conditions sont les mêmes que celles des règles (groupes, ET/OU, durée
  de stabilité, conditions natives de Home Assistant) ;
- un scénario choisi **à la main** (liste, service `project_rules.set_scenario`) reste
  actif jusqu'à ce que le choix automatique change ;
- rien n'est choisi pendant les 2 minutes qui suivent le démarrage, ni quand
  l'automatisation générale ou le projet est coupé ;
- chaque changement est inscrit au journal (« automatique » ou non).

Modifier la liste, le défaut ou le mode refait le choix au calcul suivant.
Supprimer un scénario retire les lignes qui le choisissaient.

## Notifications

Les **canaux** se définissent une seule fois dans Paramètres › Notifications :

| Type | Cible | Appel |
|---|---|---|
| Service notify | `notify.xxx` (téléphone, mail, Telegram, Alexa Media Player…) | Ce service, avec `title` et `message` |
| Entité notify | Une ou plusieurs entités `notify.xxx` | `notify.send_message` |
| Vocal : enceinte | Un moteur `tts.xxx` et une ou plusieurs enceintes `media_player.xxx` | `tts.speak` |
| Vocal : satellite Assist | `assist_satellite.xxx` | `assist_satellite.announce` |
| Script | `script.xxx` | `script.turn_on` avec le titre et le message dans les variables choisies |
| Autre service | N'importe quel service | Ce service, avec seulement les données saisies |

Un canal n'appartient à aucun projet : le même script peut servir à tous les
projets sans conflit de cibles. Un canal **désactivé** n'envoie rien, sans
erreur.

- Le formulaire **liste les éléments disponibles** dans Home Assistant pour le
  type choisi. Pour « Autre service », la recherche se fait en tapant.
- Les canaux vocaux ne lisent que le message, pas le titre. Un satellite dit
  ses messages l'un après l'autre.
- **Données supplémentaires** (YAML, facultatif) : ajoutées à l'appel, par
  exemple `language: fr` ou `data: {priority: high}`. Elles acceptent des
  modèles et les textes `{title}` et `{message}`, sans jamais remplacer la
  cible ni le message du canal. Pour un script, ce sont des variables en plus.
- Pour « Autre service », rien n'est ajouté aux données : placez-y
  `{title}` et `{message}`.
- **Mails** : les adresses se définissent dans l'intégration SMTP de Home
  Assistant, où chaque destinataire devient une entité `notify.xxx`. Un canal
  « Entité notify » peut écrire à une ou plusieurs d'entre elles.
- **Tester** envoie tout de suite un message d'essai par le canal, tel qu'il est
  enregistré, et affiche le résultat.
- Une entité absente ou indisponible est inscrite en échec au journal.

- **Règle** (section « Notifications » de l'éditeur) : envoi quand la règle
  commence à agir (elle l'emporte sur au moins une de ses entités, ou, sans
  entité, quand ses conditions sont remplies) et/ou quand elle s'arrête.
  Textes possibles : `{project}`, `{scenario}`, `{rule}`, `{targets}` et
  `{minutes}` (le délai au début, le temps pendant lequel la règle a agi à la
  fin). Si ce temps est inconnu (règle qui agissait déjà lors d'un import), un
  message de fin qui contient `{minutes}` est remplacé par le texte par défaut.
- **Modifié hors de la règle** : envoi quand une cible de la règle n'a plus
  l'état demandé (voir Vérification et modifications hors de la règle). Les
  cibles de la règle modifiées en même temps sont réunies dans une seule
  notification : elle part 10 secondes après la dernière, 1 minute au plus
  après la première. Textes possibles, en plus des précédents :
  `{changes}` (pour chaque cible, l'état constaté et l'état demandé),
  `{state}`, `{expected}` et `{until}` (quand la règle reprend la cible). Les
  états sont traduits par Home Assistant. Exemple de texte par défaut :
  « Confort : modification hors de la règle – Volet salon : position 40 %
  (attendu : position 100 %). Reprise à 11:10 au plus tard. »
- **Reprise par la règle** : envoi quand la règle reprend la cible (fin du
  délai, retour à l'état attendu, bouton Reprendre). Texte possible en plus :
  `{reason}`. Rien n'est envoyé quand c'est une autre règle qui prend la
  cible : sa propre notification de début s'en charge.
- Une règle peut avoir plusieurs notifications, chacune avec ses textes, ses
  moments (début, fin, modifié hors de la règle, reprise) et une ou plusieurs
  destinations, qui reçoivent toutes les mêmes textes.
- **Délai au début** (« si la règle agit toujours après … min », de 1 à
  1440) : la notification de début part à la fin du délai, seulement si la
  règle agit toujours, sans interruption. Si elle s'arrête avant, rien n'est
  envoyé ; si elle reprend, le délai repart de zéro. Exemple : annoncer
  qu'une règle « Ne rien faire » bloque depuis 15 minutes. Le délai ne
  retarde pas les actions de la règle.
- **À la fin** part toujours tout de suite, que la notification de début soit
  partie ou non.
- Le délai compte aussi pendant un arrêt de Home Assistant : s'il s'est
  terminé pendant l'arrêt et que la règle agit toujours, la notification part
  après le démarrage. Une règle coupée pendant le délai n'envoie rien.
- **Projet** (carte « Choix du scénario ») : envoi à chaque changement de
  scénario, automatique ou à la main. Textes possibles : `{project}`,
  `{scenario}`, `{previous}`.
- Un texte vide est remplacé par un texte par défaut dans la langue de Home
  Assistant.
- Rien n'est envoyé au point de départ qui suit un import, pendant les
  2 minutes qui suivent le démarrage, ni quand une règle ou un projet est
  coupé. L'état est conservé : un redémarrage ne renvoie pas les mêmes
  notifications.
- Chaque envoi, réussi ou en échec (service absent, erreur, pas de réponse
  après 30 secondes, ou 2 minutes pour les types « Vocal » et « Autre
  service »), est inscrit au journal. Il n'y a pas de nouvel essai.
- Un canal supprimé alors qu'il est encore utilisé produit une erreur au
  journal au lieu d'un envoi.

## Import et export

Dans Paramètres › Sauvegarde, une fenêtre propose la configuration générale
(paramètres et canaux) et chaque projet, tous cochés au départ. À l'import, un
projet coché est ajouté ou remplace entièrement l'existant ; un projet décoché
ou absent du fichier reste tel quel.

Sans la configuration générale, le fichier ne contient que le nom et le type
des canaux utilisés. Ceux que vous n'avez pas sont créés désactivés, à
compléter dans Paramètres › Notifications.

Les services, eux, traitent toujours toute la configuration : un projet absent
du fichier importé est supprimé.

Si deux projets utilisent la même entité, ou si le fichier est incohérent
(projet inconnu, nom en double, projet sans scénario, action invalide,
règle ou scénario sans nom), tout l'import est refusé
et rien n'est modifié. Un import ou un export refusé affiche la raison, aussi
avec les services `project_rules.import_config` et `project_rules.export_config`.

### Anciennes configurations

L'identifiant interne d'une règle ou d'un scénario commence maintenant par son
projet (`chauffage_rdc__confort`) : le même nom peut servir dans plusieurs
projets. La configuration enregistrée et les anciens exports sont convertis
automatiquement, sans rien envoyer. Une automatisation qui appelle
`project_rules.set_scenario` avec un ancien identifiant de scénario continue de
marcher, même si un autre projet a depuis un scénario du même nom.

Les versions 0.1.6 et antérieures n'avaient pas de règles indépendantes du
scénario. Dans un projet qui a plusieurs scénarios, les règles en tête de liste
qui s'appliquent dans tous le deviennent. Une règle placée sous une règle de
certains scénarios seulement reste avec elles, pour que la règle qui l'emporte
ne change pas.

Dans les premières versions, chaque projet déclarait ses cibles. La
configuration enregistrée et les anciens exports sont convertis
automatiquement :

- les commandes par type de cible deviennent des actions ;
- une règle qui s'appliquait à toutes les cibles du projet reçoit la liste de
  celles qui existaient ;
- une cible sans commande ne peut pas être conservée (sauf dans une règle
  « Ne rien faire »). La règle ne l'emporte donc plus pour elle, et une autre
  peut prendre sa place. Chaque cas est indiqué dans les journaux de Home
  Assistant ;
- les identifiants qui ne sont pas des entités sont retirés ;
- rien n'est envoyé au premier calcul : les règles qui l'emportent à ce
  moment-là servent de point de départ. C'est aussi le cas si au moins un
  projet était en mode test (supprimé depuis). Les changements suivants envoient
  les actions.

## Journal

![Onglet Journal : commandes, règles, modifications hors de la règle et changements de scénario](images/journal.png)

Le journal garde 3 jours d'événements. Il se filtre par projet et par type
d'événement (dont « Notification »). Avec un projet, les événements communs à tous les projets restent
affichés. Les événements d'un projet supprimé restent visibles dans « Tous les
projets ».

## Organisation du code

| Fichier (`custom_components/project_rules/`) | Rôle |
| --- | --- |
| `engine.py` | Évaluation des conditions et choix de la règle |
| `ha_condition.py` | Conditions natives de Home Assistant |
| `sun.py` | Position et horaires du soleil |
| `models.py` | Projets, scénarios, règles, conditions |
| `commands.py` | Validation des actions et services autorisés |
| `executor.py` | Envoi des commandes, attentes et nouveaux essais, vérification et cibles hors de la règle |
| `verify.py` | État attendu après chaque service |
| `notify.py` | Canaux et envoi des notifications |
| `target_notify.py` | Notifications des cibles modifiées hors de la règle et reprises |
| `coordinator.py` | Cycle d'évaluation, suivi des entités, journal |
| `latch.py` | Règles de sécurité à réarmement manuel |
| `storage.py` | Stockage, import et export |
| `transfer.py` | Canaux d'un export ou import partiel |
| `ids.py` | Identifiants des règles et scénarios, conversion des anciens |
| `independent.py` | Règles indépendantes du scénario des anciennes configurations |
| `entities.py` | Appareils et entités des projets |
| `select.py`, `switch.py` | Liste du scénario et interrupteur de chaque projet |
| `sensor.py`, `button.py`, `binary_sensor.py` | Capteur « Cibles hors de la règle », boutons « Reprendre » et « Réarmer tout », capteur « Sécurité à réarmer » |
| `api.py`, `services.py` | API WebSocket et services |
| `panel/` | Panneau : état, règles, scénarios, paramètres, journal |
| `i18n.py`, `strings.json`, `translations/` | Textes envoyés par Home Assistant (journal, notifications, erreurs) |
| `brand/` | Icône et logo de l'intégration (`icon.png`, `logo.png` et leurs versions `@2x`), demandés par HACS |

## Renommer le projet

Le domaine et le nom affiché sont définis dans `const.py` (`DOMAIN`, `NAME`).
Ils sont aussi écrits en toutes lettres dans :

- le nom du dossier `custom_components/project_rules/` ;
- `manifest.json`, `hacs.json`, `strings.json` et `translations/` ;
- `__init__.py` (`PANEL_URL_BASE`, `PANEL_MODULE`, nom de l'élément) ;
- `panel/` : `project-rules-panel.js`, commandes `project_rules/…`, titre, liens GitHub ;
- les classes `Rules…`, les tests et `.github/`.

## Tests

```bash
python -m pytest tests/
```

## Origine et licence

Le moteur vient de
[CoverAutomatic](https://github.com/slemeur91/CoverAutomatic), fork du projet
de [crandler](https://github.com/crandler/CoverAutomatic). Licence MIT, voir
[LICENSE](LICENSE).
