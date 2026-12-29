# Space Updates

Le notizie più rilevanti del settore spaziale in una pagina, aggiornata ogni due giorni da GitHub Actions e pubblicata con GitHub Pages. Non servono server, chiavi o abbonamenti.

## Attivazione

1. In **Settings > Pages**, alla voce **Source**, scegli **GitHub Actions**.
2. In **Actions > Aggiorna Space Updates**, premi **Run workflow**.

Dopo circa un minuto il sito è su `https://<utente>.github.io/<repository>/`.

## Come funziona

Ogni mattina GitHub avvia `aggiorna.py`, che raccoglie le notizie solo se dall'ultima volta sono passate circa 44 ore. Lo script:

1. legge Spaceflight News API (NASA, ESA, Reuters, SpaceNews e altre) e i feed di ASI, AstroSpace e China in Space;
2. scarta doppioni, rubriche e notizie fuori periodo;
3. unisce gli articoli sullo stesso fatto e assegna un punteggio: contano il numero di testate, la data, la fonte e le parole chiave;
4. divide le notizie per paese e per argomento: mostra quelle degli ultimi quattro giorni e, se sono meno di tre, completa con articoli fino a 45 giorni prima;
5. genera `site/index.html`.

Se una fonte non risponde, la pagina usa le altre e lo segnala in fondo. Se non risponde nessuna, resta online la versione precedente.

## Modifiche

Tutto si regola in `config.json`: frequenza, fonti e loro peso, parole chiave, sezioni, paesi, numero minimo di articoli. L'aspetto è in `template.html`. Ogni modifica su `main` ripubblica il sito.

    python3 aggiorna.py --forza         # raccoglie ora
    python3 aggiorna.py --solo-pagina   # rigenera la pagina dai dati salvati
    python3 -m unittest discover tests

Il carattere Archivo è distribuito con licenza SIL Open Font License (`assets/archivo-LICENSE.txt`).
