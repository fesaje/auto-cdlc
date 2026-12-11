/// cdlc-pack: compila un proyecto de DLC Builder (.rs2dlc) a .psarc sin abrir DLC Builder.
/// Usa las mismas librerías y los mismos valores por defecto que DLC Builder ("Build Release").
/// Also lists and extracts the arrangements of a .psarc (one song, or many like the game's songs.psarc) for the
/// evaluation bench: the bass arrangement and the guitar ones (lead, rhythm, combo) as XML and the song audio as .ogg.
module CdlcPack.Program

open System
open System.IO
open Rocksmith2014.Audio
open Rocksmith2014.Common
open Rocksmith2014.DD
open Rocksmith2014.DLCProject
open Rocksmith2014.DLCProject.PackageBuilder
open Rocksmith2014.PSARC
open Rocksmith2014.SNG
open Rocksmith2014.XML.Processing
open Rocksmith2014.Common.Manifest
open System.Text.Json

type Opciones =
    { Proyecto: string
      Salida: string
      Wwise: string option
      Plataformas: Platform list
      GenerarDD: bool
      Autor: string
      Modo: string            // "compilar" | "listar" | "extraer"
      Claves: string list     // with --extraer: only these DLC keys (all when empty)
      SoloGuitarra: bool }    // with --extraer: only the guitar arrangements (what is there stays)

let uso () =
    eprintfn "Uso: cdlc-pack <proyecto.rs2dlc> [--salida CARPETA] [--wwise RUTA\\WwiseConsole.exe]"
    eprintfn "                 [--mac | --solo-mac] [--sin-dd] [--autor NOMBRE]"
    eprintfn "Sin --salida, el .psarc se deja junto al proyecto."
    eprintfn "       cdlc-pack --listar <archivo.psarc>"
    eprintfn "       cdlc-pack --extraer <archivo.psarc> --salida CARPETA [--clave CLAVE ...] [--solo-guitarra]"

let rec leerArgs (args: string list) (o: Opciones) =
    match args with
    | [] -> Ok o
    | "--salida" :: v :: resto -> leerArgs resto { o with Salida = v }
    | "--wwise" :: v :: resto -> leerArgs resto { o with Wwise = Some v }
    | "--mac" :: resto -> leerArgs resto { o with Plataformas = [ PC; Mac ] }
    | "--solo-mac" :: resto -> leerArgs resto { o with Plataformas = [ Mac ] }
    | "--sin-dd" :: resto -> leerArgs resto { o with GenerarDD = false }
    | "--autor" :: v :: resto -> leerArgs resto { o with Autor = v }
    | "--listar" :: v :: resto -> leerArgs resto { o with Modo = "listar"; Proyecto = v }
    | "--extraer" :: v :: resto -> leerArgs resto { o with Modo = "extraer"; Proyecto = v }
    | "--clave" :: v :: resto -> leerArgs resto { o with Claves = o.Claves @ [ v ] }
    | "--solo-guitarra" :: resto -> leerArgs resto { o with SoloGuitarra = true }
    | v :: resto when not (v.StartsWith "--") && o.Proyecto = "" -> leerArgs resto { o with Proyecto = v }
    | v :: _ -> Error $"Argumento no reconocido: {v}"

let compilar (o: Opciones) =
    async {
        let rutaProyecto = Path.GetFullPath(o.Proyecto)
        let! proyecto = DLCProject.load rutaProyecto |> Async.AwaitTask
        let proyecto = DLCProject.updateToneInfo proyecto

        // 1. Audio: OGG/WAV -> WEM con Wwise (sólo si hace falta, igual que DLC Builder)
        let pendientes = DLCProject.getFilesThatNeedConverting (TimeSpan.FromSeconds 3.0) proyecto |> Seq.toList
        for audio in pendientes do
            printfn "Convirtiendo audio con Wwise: %s" (Path.GetFileName audio)
            let! _ = Wwise.convertToWem o.Wwise audio
            ()

        // 2. Nombre del paquete como en "Build Release": Artista_Titulo_v1
        let nombre =
            let artista = proyecto.ArtistName.SortValue |> Option.ofString |> Option.defaultValue proyecto.ArtistName.Value
            let titulo = proyecto.Title.SortValue |> Option.ofString |> Option.defaultValue proyecto.Title.Value
            sprintf "%s_%s_v%s" artista titulo (proyecto.Version.Replace('.', '_')) |> StringValidator.fileName

        let carpeta =
            if String.IsNullOrWhiteSpace o.Salida then Path.GetDirectoryName rutaProyecto
            else Directory.CreateDirectory(o.Salida).FullName

        // 3. Configuración por defecto de DLC Builder
        let config =
            { Platforms = o.Plataformas
              BuilderVersion = "cdlc-pack (DLC Builder libs)"
              Author = proyecto.Author |> Option.defaultValue o.Autor
              AppId = AppId.CherubRock
              GenerateDD = o.GenerarDD
              ForcePhraseCreation = false
              DDConfig = { PhraseSearchThreshold = Some 80; LevelCountGeneration = LevelCountGeneration.Simple }
              ApplyImprovements = true
              SaveDebugFiles = false
              AudioConversionTask = async { return () }
              IdResetConfig = None
              ProgressReporter = None }

        // DLC Builder's arrangement checks (InstrumentalChecker). As in DLC Builder they are warnings: the package
        // is built anyway. Most matter for guitar arrangements (chord fingerings, anchors inside hand shapes).
        for arr in proyecto.Arrangements do
            match arr with
            | Arrangement.Instrumental inst ->
                let archivo = Path.GetFileName inst.XmlPath
                try
                    let xml = Rocksmith2014.XML.InstrumentalArrangement.Load inst.XmlPath
                    for aviso in ArrangementChecker.checkInstrumental xml do
                        match aviso.TimeCode with
                        | Some t -> printfn "AVISO %s %s %A %.3f" archivo (issueCode aviso.IssueType) aviso.IssueType (float t / 1000.0)
                        | None -> printfn "AVISO %s %s %A" archivo (issueCode aviso.IssueType) aviso.IssueType
                with ex ->
                    printfn "AVISO %s no se pudo comprobar: %s" archivo ex.Message
            | _ -> ()

        printfn "Compilando %s ..." nombre
        let! rutas, _ = buildPackages (WithoutPlatformOrExtension(Path.Combine(carpeta, nombre))) config proyecto
        for r in rutas do
            printfn "PSARC: %s" r
        // Verificación: reabrir el paquete de PC y leer el arreglo compilado (SNG)
        for r in rutas |> Array.filter (fun r -> r.EndsWith "_p.psarc") do
            try
                use psarc = PSARC.OpenFile r
                printfn "VERIF archivos=%d" psarc.Manifest.Length
                for sngName in psarc.Manifest |> Seq.filter (fun f -> f.EndsWith ".sng") do
                    let tmp = Path.GetTempFileName()
                    do! psarc.InflateFile(sngName, tmp) |> Async.AwaitTask
                    let! sng = SNG.readPackedFile tmp PC
                    File.Delete tmp
                    if sng.Levels.Length = 0 then
                        printfn "VERIF %s letra=%d" (Path.GetFileNameWithoutExtension sngName) sng.Vocals.Length
                    else
                        let notasMax =
                            sng.PhraseIterations
                            |> Array.sumBy (fun pi ->
                                let lvl = sng.Levels[sng.Phrases[pi.PhraseId].MaxDifficulty]
                                lvl.Notes |> Array.filter (fun n -> n.Time >= pi.StartTime && n.Time < pi.EndTime) |> Array.length)
                        let conHeroe = sng.PhraseIterations |> Array.filter (fun pi -> pi.Difficulty[2] > 0) |> Array.length
                        // chords, hand shapes and arpeggios of the hardest level of each phrase (guitar, roadmap G0)
                        let delMax (f: Level -> 'a array) (t: 'a -> float32) =
                            sng.PhraseIterations
                            |> Array.sumBy (fun pi ->
                                f sng.Levels[sng.Phrases[pi.PhraseId].MaxDifficulty]
                                |> Array.filter (fun x -> t x >= pi.StartTime && t x < pi.EndTime) |> Array.length)
                        let acordes = delMax (fun l -> l.Notes |> Array.filter (fun n -> n.ChordId >= 0)) (fun n -> n.Time)
                        let formas = delMax (fun l -> l.HandShapes) (fun h -> h.StartTime)
                        let arpegios = delMax (fun l -> l.Arpeggios) (fun h -> h.StartTime)
                        printfn "VERIF %s niveles=%d frases=%d secciones=%d notas_max=%d notas_nivel0=%d notas_puntuables=%.0f iteraciones_con_dd=%d/%d afinacion=%A duracion=%.1f acordes=%d formas=%d arpegios=%d plantillas=%d"
                            (Path.GetFileNameWithoutExtension sngName) sng.Levels.Length sng.Phrases.Length
                            sng.Sections.Length notasMax sng.Levels[0].Notes.Length sng.MetaData.MaxNotesAndChords
                            conHeroe sng.PhraseIterations.Length sng.MetaData.Tuning sng.MetaData.SongLength
                            acordes formas arpegios sng.Chords.Length
            with ex ->
                printfn "VERIF error=%s" ex.Message
        return rutas
    }

// ---------------------------------------------------------------- arrangements of a .psarc
/// An instrumental arrangement as read from its manifest (bass, or guitar: lead, rhythm, combo). The manifest is
/// read as plain JSON, so that a field the library doesn't expect never hides a song; the library's typed
/// attributes (for the XML metadata and tones) are kept when they can be read. Songs on the game disc have no DLC
/// key: a song is identified by its bass manifest's name ("…/policeeverybreath_bass.json" -> "policeeverybreath");
/// its guitar arrangements are the ones whose manifest name starts with that id.
type Arreglo =
    { Id: string
      Tipo: string            // "bass" | "lead" | "rhythm" | "combo"
      Manifiesto: string
      Atributos: Attributes option
      Artista: string
      Titulo: string
      Album: string
      Anio: int
      ClaveDlc: string
      Banco: string
      Principal: bool         // represent = 1 (the arrangement the game shows first for its path)
      Extra: bool             // bonusArr = 1
      Afinacion: int array
      Cents: float
      Capo: int
      Duracion: float }

let private idDeManifiesto (ruta: string) =
    let nombre = Path.GetFileNameWithoutExtension(ruta)
    let i = nombre.LastIndexOf("_bass", StringComparison.OrdinalIgnoreCase)
    if i > 0 then nombre.Substring(0, i) else nombre

/// "xxx_lead2" -> "xxx" when nothing better is known (the guitar arrangements are matched to their song by the bass
/// id, see leerArreglos).
let private idSinArreglo (ruta: string) =
    let nombre = Path.GetFileNameWithoutExtension(ruta)
    let m = Text.RegularExpressions.Regex.Match(nombre, "^(.+?)_(bass|lead|rhythm|combo)\\d*$",
                                                Text.RegularExpressions.RegexOptions.IgnoreCase)
    if m.Success then m.Groups[1].Value else nombre

let private leerManifiesto (psarc: PSARC) (ruta: string) =
    async {
        use! s = psarc.GetEntryStream(ruta) |> Async.AwaitTask
        use memoria = new MemoryStream()
        do! s.CopyToAsync(memoria) |> Async.AwaitTask
        let bytes = memoria.ToArray()
        let! tipado =
            async {
                use m = new MemoryStream(bytes)
                let! man = (Manifest.fromJsonStream m).AsTask() |> Async.AwaitTask
                return Manifest.getSingletonAttributes man
            }
            |> Async.Catch
        use doc = JsonDocument.Parse(bytes)
        let entrada = doc.RootElement.GetProperty("Entries").EnumerateObject() |> Seq.head
        let at = entrada.Value.GetProperty("Attributes")
        let campo (padre: JsonElement) (n: string) =
            match padre.TryGetProperty(n) with
            | true, v -> Some v
            | _ -> None
        let texto n =
            match campo at n with
            | Some v when v.ValueKind = JsonValueKind.String -> v.GetString()
            | _ -> ""
        let numero (padre: JsonElement) n =
            match campo padre n with
            | Some v when v.ValueKind = JsonValueKind.Number -> v.GetDouble()
            | Some v when v.ValueKind = JsonValueKind.String ->
                match Double.TryParse(v.GetString(), Globalization.NumberStyles.Float, Globalization.CultureInfo.InvariantCulture) with
                | true, x -> x
                | _ -> 0.0
            | _ -> 0.0
        let props = campo at "ArrangementProperties"
        let prop n = props |> Option.map (fun p -> numero p n) |> Option.defaultValue 0.0
        let nombreArr = texto "ArrangementName"
        let tipo =
            if nombreArr = "Bass" || prop "pathBass" = 1.0 then Some "bass"
            elif nombreArr = "Combo" then Some "combo"
            elif nombreArr = "Lead" then Some "lead"
            elif nombreArr = "Rhythm" then Some "rhythm"
            elif prop "pathLead" = 1.0 then Some "lead"
            elif prop "pathRhythm" = 1.0 then Some "rhythm"
            else None                                   // vocals, showlights...
        let principal = props.IsNone || prop "represent" = 1.0
        let afinacion =
            match campo at "Tuning" with
            | Some t when t.ValueKind = JsonValueKind.Object -> [| for k in 0..5 -> int (numero t $"string%d{k}") |]
            | _ -> Array.zeroCreate 6
        let arreglo =
            tipo
            |> Option.map (fun tipo ->
                { Id = (if tipo = "bass" then idDeManifiesto ruta else idSinArreglo ruta)
                  Tipo = tipo
                  Manifiesto = ruta
                  Atributos = (match tipado with Choice1Of2 a -> Some a | Choice2Of2 _ -> None)
                  Artista = texto "ArtistName"
                  Titulo = texto "SongName"
                  Album = texto "AlbumName"
                  Anio = int (numero at "SongYear")
                  ClaveDlc = texto "DLCKey"
                  Banco = texto "SongBank"
                  Principal = principal
                  Extra = prop "bonusArr" = 1.0
                  Afinacion = afinacion
                  Cents = numero at "CentOffset"
                  Capo = int (numero at "CapoFret")
                  Duracion = numero at "SongLength" })
        return arreglo, (match tipado with Choice2Of2 e -> Some e.Message | _ -> None)
    }

/// The arrangement of each kind that the song keeps: represent first, then not a bonus one, then the plain manifest
/// name ("xxx_lead" before "xxx_lead2").
let private ordenPrincipal (a: Arreglo) =
    (not a.Principal, a.Extra, Path.GetFileNameWithoutExtension(a.Manifiesto).Length, a.Manifiesto)

/// Every instrumental arrangement in the package (a package from the game, songs.psarc, holds many songs; a DLC or
/// CDLC, one), and the main bass arrangement of each song. Guitar arrangements get the id of the song whose bass
/// id their manifest name starts with (the longest such id), so that both always agree. Prints "INFO ..." lines on
/// how the manifests were read.
let leerArreglos (psarc: PSARC) =
    async {
        let jsons = psarc.Manifest |> List.filter (fun f -> f.StartsWith "manifests" && f.EndsWith ".json")
        let! leidos = jsons |> List.map (fun f -> leerManifiesto psarc f |> Async.Catch) |> Async.Sequential
        let errores = leidos |> Array.choose (function Choice2Of2 e -> Some e.Message | _ -> None)
        let sinTipo = leidos |> Array.choose (function Choice1Of2 (_, Some e) -> Some e | _ -> None)
        let todos = leidos |> Array.choose (function Choice1Of2 (Some a, _) -> Some a | _ -> None)
        let bajos =
            todos
            |> Array.filter (fun a -> a.Tipo = "bass")
            |> Array.groupBy (fun b -> b.Id)
            |> Array.map (fun (_, bs) -> bs |> Array.sortByDescending (fun b -> b.Principal) |> Array.head)
        let idsBajo = bajos |> Array.map (fun b -> b.Id) |> Array.sortByDescending (fun i -> i.Length)
        let guitarras =
            todos
            |> Array.filter (fun a -> a.Tipo <> "bass")
            |> Array.map (fun g ->
                let nombre = Path.GetFileNameWithoutExtension(g.Manifiesto)
                match idsBajo |> Array.tryFind (fun i -> nombre.StartsWith(i + "_", StringComparison.OrdinalIgnoreCase)) with
                | Some i -> { g with Id = i }
                | None -> g)
        eprintfn "INFO manifiestos=%d bajos=%d guitarras=%d ilegibles=%d sin_atributos=%d"
            jsons.Length bajos.Length guitarras.Length errores.Length sinTipo.Length
        for e in Array.truncate 3 errores do
            eprintfn "INFO ilegible: %s" e
        for e in Array.truncate 3 sinTipo do
            eprintfn "INFO sin atributos: %s" e
        return bajos, guitarras
    }

/// The guitar arrangements of one song: the main one of each kind (lead, rhythm, combo) and the others.
let guitarrasDe (guitarras: Arreglo array) (id: string) =
    let suyas = guitarras |> Array.filter (fun g -> g.Id = id)
    let principales =
        suyas
        |> Array.groupBy (fun g -> g.Tipo)
        |> Array.map (fun (_, gs) -> gs |> Array.sortBy ordenPrincipal |> Array.head)
        |> Array.sortBy (fun g -> match g.Tipo with "lead" -> 0 | "rhythm" -> 1 | _ -> 2)
    let otras = suyas |> Array.filter (fun g -> not (Array.contains g principales))
    principales, otras

let private nombreManifiesto (a: Arreglo) = Path.GetFileNameWithoutExtension(a.Manifiesto)

let private datosGuitarra (g: Arreglo) =
    {| ``type`` = g.Tipo
       manifest = nombreManifiesto g
       represent = g.Principal
       bonus = g.Extra
       tuning = g.Afinacion
       cents = g.Cents
       capo = g.Capo |}

let private datos (b: Arreglo) (guitarras: Arreglo array) =
    let principales, otras = guitarrasDe guitarras b.Id
    {| key = b.Id
       dlc_key = b.ClaveDlc
       artist = b.Artista
       title = b.Titulo
       album = b.Album
       year = b.Anio
       tuning = b.Afinacion
       cents = b.Cents
       song_length = b.Duracion
       guitar = principales |> Array.map datosGuitarra
       guitar_others = otras |> Array.map datosGuitarra |}

/// One line per song with a bass arrangement: "CANCION {json}" (with its guitar arrangements: "guitar" holds the
/// main one of each kind, "guitar_others" the rest).
let listar (ruta: string) =
    async {
        use psarc = PSARC.OpenFile(ruta)
        let! bajos, guitarras = leerArreglos psarc
        for b in bajos do
            printfn "CANCION %s" (JsonSerializer.Serialize(datos b guitarras))
        printfn "TOTAL %d" bajos.Length
    }

/// An arrangement converted from its SNG (every difficulty level, chord templates, hand shapes) to XML.
let private aXml (psarc: PSARC) (plataforma: Platform) (a: Arreglo) (destino: string) =
    async {
        let nombre = nombreManifiesto a
        let sngRuta =
            psarc.Manifest
            |> List.find (fun f -> f.EndsWith ".sng" && Path.GetFileNameWithoutExtension(f: string) = nombre)
        let! sng =
            async {
                use! s = psarc.GetEntryStream(sngRuta) |> Async.AwaitTask
                return! SNG.fromStream s plataforma
            }
        let xml = Rocksmith2014.Conversion.ConvertInstrumental.sngToXml a.Atributos sng
        xml.Save(destino)
    }

/// The guitar arrangements of a song into its folder: lead_RS2.xml, rhythm_RS2.xml and combo_RS2.xml (the main one
/// of each kind the song has) and guitar.json (what was taken out and the arrangements left out). Returns the kinds
/// written.
let private extraerGuitarras (psarc: PSARC) (plataforma: Platform) (guitarras: Arreglo array) (b: Arreglo) (carpeta: string) =
    async {
        let principales, otras = guitarrasDe guitarras b.Id
        let escritos = ResizeArray()
        for g in principales do
            let archivo = $"%s{g.Tipo}_RS2.xml"
            do! aXml psarc plataforma g (Path.Combine(carpeta, archivo))
            escritos.Add(g.Tipo)
        let info =
            {| key = b.Id
               arrangements = principales |> Array.map (fun g -> {| datosGuitarra g with file = $"%s{g.Tipo}_RS2.xml" |})
               others = otras |> Array.map datosGuitarra |}
        File.WriteAllText(Path.Combine(carpeta, "guitar.json"), JsonSerializer.Serialize(info))
        return List.ofSeq escritos
    }

/// For each chosen song (by its key, as --listar gives it), a folder with bass_RS2.xml (the arrangement
/// converted from the SNG, every difficulty level), audio.ogg (the song audio), info.json and its guitar
/// arrangements (see extraerGuitarras). With soloGuitarra, only the guitar files: what is already there is left as
/// it is. "EXTRAIDA <folder> guitar=lead,rhythm" or "ERROR <key> <message>" per song.
let extraer (ruta: string) (salida: string) (claves: string list) (soloGuitarra: bool) =
    async {
        let plataforma = Platform.fromPackageFileName ruta
        use psarc = PSARC.OpenFile(ruta)
        let contenido = psarc.Manifest
        let! bajos, guitarras = leerArreglos psarc
        let elegidos = bajos |> Array.filter (fun b -> claves.IsEmpty || List.contains b.Id claves)
        let mutable bien = 0
        for b in elegidos do
            let! resultado =
                async {
                    let carpeta = Directory.CreateDirectory(Path.Combine(salida, StringValidator.fileName b.Id)).FullName
                    if not soloGuitarra then
                        do! aXml psarc plataforma b (Path.Combine(carpeta, "bass_RS2.xml"))
                        let banco =
                            let bancos = contenido |> List.filter (fun f -> f.EndsWith ".bnk" && not (f.Contains "_preview"))
                            if b.Banco <> "" then
                                bancos |> List.tryFind (fun f -> f.EndsWith(b.Banco, StringComparison.OrdinalIgnoreCase))
                            else
                                None
                            |> Option.orElse (bancos |> List.tryFind (fun f ->
                                Path.GetFileNameWithoutExtension(f: string).Equals($"song_%s{b.Id}", StringComparison.OrdinalIgnoreCase)))
                            |> Option.defaultWith (fun () -> failwith $"no sound bank for %s{b.Id}")
                        let! idWem =
                            async {
                                use! s = psarc.GetEntryStream(banco) |> Async.AwaitTask
                                return
                                    match SoundBank.readFileId s plataforma with
                                    | Ok id -> id
                                    | Error e -> failwith e
                            }
                        let wemRuta =
                            contenido |> List.find (fun f -> f.EndsWith ".wem" && Path.GetFileNameWithoutExtension(f: string) = string idWem)
                        let wem = Path.Combine(carpeta, "audio.wem")
                        do! psarc.InflateFile(wemRuta, wem) |> Async.AwaitTask
                        Rocksmith2014.Audio.Conversion.wemToOgg wem
                        File.Delete wem
                        let d = datos b guitarras
                        // info.json as before (the bench reads it), without the guitar lists (those go in guitar.json)
                        File.WriteAllText(Path.Combine(carpeta, "info.json"),
                                          JsonSerializer.Serialize({| key = d.key; dlc_key = d.dlc_key; artist = d.artist
                                                                      title = d.title; album = d.album; year = d.year
                                                                      tuning = d.tuning; cents = d.cents
                                                                      song_length = d.song_length |}))
                    let! tipos = extraerGuitarras psarc plataforma guitarras b carpeta
                    return carpeta, tipos
                }
                |> Async.Catch
            match resultado with
            | Choice1Of2 (carpeta, tipos) ->
                bien <- bien + 1
                printfn "EXTRAIDA %s guitar=%s" carpeta (String.Join(",", tipos))
            | Choice2Of2 ex ->
                printfn "ERROR %s %s" b.Id (ex.Message.Replace('\n', ' '))
        printfn "TOTAL %d de %d" bien elegidos.Length
        return bien = elegidos.Length
    }

[<EntryPoint>]
let main argv =
    Console.OutputEncoding <- Text.Encoding.UTF8
    let porDefecto =
        { Proyecto = ""; Salida = ""; Wwise = None; Plataformas = [ PC ]; GenerarDD = true; Autor = "cdlc-bajo"
          Modo = "compilar"; Claves = []; SoloGuitarra = false }
    match leerArgs (List.ofArray argv) porDefecto with
    | Error e ->
        eprintfn "%s" e; uso (); 2
    | Ok o when o.Proyecto = "" || not (File.Exists o.Proyecto) ->
        eprintfn "No encuentro el proyecto: '%s'" o.Proyecto; uso (); 2
    | Ok o when o.Modo = "listar" || o.Modo = "extraer" ->
        try
            if o.Modo = "listar" then
                listar o.Proyecto |> Async.RunSynchronously
                0
            elif String.IsNullOrWhiteSpace o.Salida then
                eprintfn "Falta --salida CARPETA"; 2
            elif extraer o.Proyecto o.Salida o.Claves o.SoloGuitarra |> Async.RunSynchronously then 0
            else 1
        with ex ->
            let rec raiz (e: exn) = if isNull e.InnerException then e else raiz e.InnerException
            eprintfn "ERROR: %s" (raiz ex).Message
            1
    | Ok o ->
        try
            compilar o |> Async.RunSynchronously |> ignore
            0
        with ex ->
            let rec raiz (e: exn) = if isNull e.InnerException then e else raiz e.InnerException
            eprintfn "ERROR: %s" (raiz ex).Message
            1
