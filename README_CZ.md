# Regulace XCC pro Home Assistant

Integrace pro Home Assistant a regulace XCC tepelných čerpadel AC Heating, včetně fotovoltaiky, teplé vody a topných okruhů. S regulací komunikuje přímo po místní síti, bez cloudu. [English](README.md)

- Čte stránky, které vaše regulace používá, podle její vlastní nabídky. Výběr můžete změnit.
- Ukazuje teploty, výkony, stavy a ceny a umožňuje měnit nastavení, která nabízí webové rozhraní regulace, včetně týdenních programů a ekvitermních křivek.
- Hlásí poruchy regulace a neúplná data jako entity, na kterých můžete postavit upozornění.
- Vše pojmenuje česky nebo anglicky.

Na dotazy jsou [Discussions](https://github.com/pvyleta/xcc-integration/discussions), klidně česky, na chyby [Issues](https://github.com/pvyleta/xcc-integration/issues). Změny mezi verzemi popisuje [seznam změn](INTEGRATION_CHANGELOG.md) (anglicky).

Inspirací byl projekt [xcc-graph](https://github.com/Pdobry/xcc-graph).

## Instalace

Potřebujete Home Assistant 2024.12 nebo novější a [HACS](https://hacs.xyz).

1. V HACS otevřete nabídku se třemi tečkami, zvolte **Custom repositories** a přidejte `https://github.com/pvyleta/xcc-integration` s kategorií **Integration**.
2. V HACS najděte **XCC Heat Pump Controller**, stáhněte ho a restartujte Home Assistant.
3. V **Nastavení > Zařízení a služby > Přidat integraci** zvolte **XCC Heat Pump Controller**.
4. Zadejte IP adresu regulace, uživatelské jméno a heslo (obojí je `xcc`, pokud jste je nezměnili). Pro české názvy zvolte češtinu, výchozí je angličtina.
5. Vyberte stránky, které se mají číst. Ty, které regulace hlásí jako používané, jsou už zaškrtnuté.

Bez HACS zkopírujte `custom_components/xcc` do složky `custom_components` v konfiguraci Home Assistantu, restartujte ho a pokračujte krokem 3.

## Nastavení

Najdete je na stránce integrace v její konfiguraci (tlačítko s ozubeným kolem).

| Nastavení | Význam |
|---|---|
| Interval skenování | Počet sekund mezi dvěma čteními regulace: 10 až 3600, výchozí je 120 |
| Jazyk | Jazyk názvů entit a voleb ve výběrech. ID entit se nemění, ale automatizace, které nastavují výběr podle textu, potřebují text v novém jazyce |
| Stránky ke čtení | Odškrtnutím stránky zmizí její entity, po opětovném zaškrtnutí se vrátí pod stejnými ID |
| Přegenerovat ID entit | Jednorázově vrátí všem entitám standardní ID `xcc_`. Je určené pro stará ID, která obsahují IP adresu regulace, ale přepíše i ID, která jste si zvolili sami. Přejmenované entity začnou s prázdnou historií |

## Entity

ID entity je `xcc_` a název, který hodnotě dává sama regulace, například `sensor.xcc_svenku`. Entity jsou rozdělené do zařízení podle stránek regulace:

| Zařízení | Příklady |
|---|---|
| Topné okruhy | Požadované teploty, ekvitermní křivka, časové programy. První okruh má názvy bez předpony, další začínají `xcc_okruh<n>_` |
| Zóny | Termostat (`climate.xcc_mzona<n>`) pro každou zónu řízenou podle teploty v místnosti, dále požadované teploty a stavy jednotlivých zón, `xcc_mzona<n>_` |
| Teplá voda | Teploty, sanitace, cirkulace |
| Fotovoltaika, FV měnič | Výroba, baterie, omezení přetoků, měsíční cíle nabití baterie |
| Spotové ceny | Ceny a nastavení, která je využívají |
| Pomocný zdroj | Záložní ohřev |
| Stav jednotky, nastavení tepelného čerpadla | Stavy jednotky, korekce čidel, omezení výkonu |

Ostatní stránky z nabídky regulace, například bazén, solár nebo větrání, dostanou zařízení pojmenované podle nabídky.

Dvě entity hlídají samotný systém:

- `binary_sensor.xcc_system_fault` je zapnutý, když regulace hlásí poruchu. Podrobnosti jsou v [Controller system faults](docs/system-faults.md) (anglicky).
- `binary_sensor.xcc_data_incomplete` je zapnutý, když několik čtení za sebou selhalo nebo v nich chyběla stránka.

### Přepínače, které regulace skrývá

Regulace má mnoho hodnot zapnuto/vypnuto, které její webové rozhraní nenabízí, většinou servisní nastavení. V Home Assistantu jsou to přepínače, které jsou **ve výchozím stavu zakázané**. Po povolení do regulace opravdu zapisují a nikde není popsáno, co dělají: špatný přepínač může zastavit topení nebo poškodit zařízení. Povolte jen ten, u kterého víte, co znamená.

## Řešení potíží

| Potíž | Co zkontrolovat |
|---|---|
| Nelze se připojit | Webové rozhraní regulace se na stejné adrese otevře v prohlížeči, ze sítě, ve které je Home Assistant |
| Neplatné jméno nebo heslo | Stejné přihlášení funguje ve webovém rozhraní. Když heslo později změníte, Home Assistant si řekne o nové |
| Chybí stránka nebo její entity | Stránka je zaškrtnutá v konfiguraci integrace. Když něco povolíte v regulaci, načtěte integraci znovu |
| Vypršení času nebo chybějící data | Regulace obslouží jen jedno spojení najednou. Zavřete ostatní programy, které ji čtou, nebo prodlužte interval skenování |

K hlášení chyby přiložte ladicí protokol: na stránce integrace zapněte ladicí protokolování, chybu zopakujte a protokolování zase vypněte. Než ho odešlete, odstraňte z něj své jméno a adresu.

## Vývoj

Vývojové prostředí, testy a nástroj na uložení všech stránek regulace popisuje [anglické README](README.md#development).

## Licence

[MIT](LICENSE)
