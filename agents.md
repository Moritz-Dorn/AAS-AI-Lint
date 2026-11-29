dieses repository enthält mein ai linter projekt.

der linter nimmt eine verwaltungsschale (Asset administration shell) und gibt eine vermutung ab ob bekannte modellierungsfehler in dem modell vorliegen könnten.

kern des linters sind fragen und views.
Eine Frage kann aus weiteren fragen bestehen.
Letztendlich legt eine frage jedoch fest auf welche elementart sie angewendet werden soll, welche sub-fragen über dieses element gestellt werden und in welchen view das modell vom untersuchten element aus transofrmiert werden muss, um die frage zu beantworten.


der komponentenhafte Ablauf des linter soll sein.

1. wende linter auf file an
2. linter lädt fragen korpus
3. pro frage führt der linter einen run durch
4. in einem run wird erst eine liste an kandidaten erstellt, für die diefrage relevant ist.
5. für jede subfrage wird der kandidat in den passenden view transformiert
6. der view bildet den state für die frage an das decider modell
7. es gibt eine kosten/auswertungsfunktion, die alle sub-fragen in ein verhältnis setzt und einen finalen score ermittelt.



