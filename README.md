# Lodě pro dva hráče

Jednoduchá online hra Lodě bez instalace balíčků. Hráči si pošlou kód
místnosti nebo odkaz, každý rozmístí flotilu a pak se střídají ve střelbě.

## Spuštění

Je potřeba Python 3.9 nebo novější. Ve složce projektu spusť:

```powershell
python server.py
```

Otevři <http://localhost:8000>. Pro hru na stejné Wi-Fi síti otevře druhý hráč
adresu `http://IP_ADRESA_POČÍTAČE:8000`; může být potřeba povolit port 8000
ve firewallu.

### Hraní přes internet

Server musí běžet na počítači nebo hostingu, který je dostupný z internetu.
Spusť ho tam příkazem `python server.py` a zpřístupni jeho port (výchozí 8000).
Potom kamarádovi pošli odkaz z tlačítka **Pozvat hráče**. Herní místnosti
se uchovávají v paměti serveru a po jeho restartu se smažou.

Port lze změnit například takto:

```powershell
python server.py --port 8080
```

## Ovládání

1. Jeden hráč založí místnost a sdílí vygenerovaný odkaz nebo šestimístný kód.
2. Po připojení obou hráčů klikáním na vlastní mapu rozmísti lodě; tlačítkem
   **Otočit loď** změníš jejich směr.
3. Hráči se střídají v tazích. Vyhrává ten, kdo jako první zasáhne všechna
   políčka soupeřovy flotily.

Testy serveru spustíš příkazem `python -m unittest discover -s tests`.
