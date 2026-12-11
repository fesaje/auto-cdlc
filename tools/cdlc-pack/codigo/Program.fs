/// cdlc-pack: compila un proyecto de DLC Builder (.rs2dlc) a .psarc sin abrir DLC Builder.
/// Usa las mismas librerías y los mismos valores por defecto que DLC Builder ("Build Release").
/// Also lists and extracts the bass arrangements of a .psarc (one song, or many like the game's songs.psarc)
/// for the evaluation bench: the arrangement as XML and the song audio as .ogg.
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
      Claves: string list }   // with --extraer: only these DLC keys (all when empty)

let uso () =
    eprintfn "Uso: cdlc-pack <proyecto.rs2dlc> [--salida CARPETA] [--wwise RUTA\\WwiseConsole.exe]"
    eprintfn "                 [--mac | --solo-mac] [--sin-dd] [--autor NOMBRE]"
    eprintfn "Sin --salida, el .psarc se deja junto al proyecto."
    eprintfn "       cdlc-pack --listar <archivo.psarc>"
    eprintfn "       cdlc-pack --extraer <archivo.psarc> --salida CARPETA [--clave CLAVE ...]"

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

// ---------------------------------------------------------------- bass arrangements of a .psarc
/// A song's bass arrangement as read from its manifest. The manifest is read as plain JSON, so that a field
/// the library doesn't expect never hides a song; the library's typed attributes (for the XML metadata and
/// tones) are kept when they can be read. Songs on the game disc have no DLC key: a song is identified by
/// its manifest's name ("…/policeeverybreath_bass.json" -> "policeeverybreath").
type Bajo =
    { Id: string
      Manifiesto: string
      Atributos: Attributes option
      Artista: string
      Titulo: string
      Album: string
      Anio: int
      ClaveDlc: string
      Banco: string
      Principal: bool
      Afinacion: int array
      Cents: float
      Duracion: float }

let private idDeManifiesto (ruta: string) =
    let nombre = Path.GetFileNameWithoutExtension(ruta)
    let i = nombre.LastIndexOf("_bass", StringComparison.OrdinalIgnoreCase)
    if i > 0 then nombre.Substring(0, i) else nombre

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
        let esBajo = texto "ArrangementName" = "Bass" || prop "pathBass" = 1.0
        let principal = props.IsNone || prop "represent" = 1.0
        let afinacion =
            match campo at "Tuning" with
            | Some t when t.ValueKind = JsonValueKind.Object -> [| for k in 0..5 -> int (numero t $"string%d{k}") |]
            | _ -> Array.zeroCreate 6
        let bajo =
            { Id = idDeManifiesto ruta
              Manifiesto = ruta
              Atributos = (match tipado with Choice1Of2 a -> Some a | Choice2Of2 _ -> None)
              Artista = texto "ArtistName"
              Titulo = texto "SongName"
              Album = texto "AlbumName"
              Anio = int (numero at "SongYear")
              ClaveDlc = texto "DLCKey"
              Banco = texto "SongBank"
              Principal = principal
              Afinacion = afinacion
              Cents = numero at "CentOffset"
              Duracion = numero at "SongLength" }
        return (if esBajo then Some bajo else None), (match tipado with Choice2Of2 e -> Some e.Message | _ -> None)
    }

/// The main bass arrangement of every song in the package. A package from the game (songs.psarc) holds many
/// songs; a DLC or CDLC, one. Prints "INFO ..." lines on how the manifests were read.
let leerBajos (psarc: PSARC) =
    async {
        let jsons = psarc.Manifest |> List.filter (fun f -> f.StartsWith "manifests" && f.EndsWith ".json")
        let! leidos = jsons |> List.map (fun f -> leerManifiesto psarc f |> Async.Catch) |> Async.Sequential
        let errores = leidos |> Array.choose (function Choice2Of2 e -> Some e.Message | _ -> None)
        let sinTipo = leidos |> Array.choose (function Choice1Of2 (_, Some e) -> Some e | _ -> None)
        let bajos =
            leidos
            |> Array.choose (function Choice1Of2 (Some b, _) -> Some b | _ -> None)
            |> Array.groupBy (fun b -> b.Id)
            |> Array.map (fun (_, bs) -> bs |> Array.sortByDescending (fun b -> b.Principal) |> Array.head)
        eprintfn "INFO manifiestos=%d bajos=%d ilegibles=%d sin_atributos=%d" jsons.Length bajos.Length errores.Length sinTipo.Length
        for e in Array.truncate 3 errores do
            eprintfn "INFO ilegible: %s" e
        for e in Array.truncate 3 sinTipo do
            eprintfn "INFO sin atributos: %s" e
        return bajos
    }

let private datos (b: Bajo) =
    {| key = b.Id
       dlc_key = b.ClaveDlc
       artist = b.Artista
       title = b.Titulo
       album = b.Album
       year = b.Anio
       tuning = b.Afinacion
       cents = b.Cents
       song_length = b.Duracion |}

/// One line per song with a bass arrangement: "CANCION {json}".
let listar (ruta: string) =
    async {
        use psarc = PSARC.OpenFile(ruta)
        let! bajos = leerBajos psarc
        for b in bajos do
            printfn "CANCION %s" (JsonSerializer.Serialize(datos b))
        printfn "TOTAL %d" bajos.Length
    }

/// For each chosen song (by its key, as --listar gives it), a folder with bass_RS2.xml (the arrangement
/// converted from the SNG, every difficulty level), audio.ogg (the song audio) and info.json.
/// "EXTRAIDA <folder>" or "ERROR <key> <message>" per song.
let extraer (ruta: string) (salida: string) (claves: string list) =
    async {
        let plataforma = Platform.fromPackageFileName ruta
        use psarc = PSARC.OpenFile(ruta)
        let contenido = psarc.Manifest
        let! bajos = leerBajos psarc
        let elegidos = bajos |> Array.filter (fun b -> claves.IsEmpty || List.contains b.Id claves)
        let mutable bien = 0
        for b in elegidos do
            let! resultado =
                async {
                    let carpeta = Directory.CreateDirectory(Path.Combine(salida, StringValidator.fileName b.Id)).FullName
                    let nombre = Path.GetFileNameWithoutExtension(b.Manifiesto)
                    let sngRuta =
                        contenido |> List.find (fun f -> f.EndsWith ".sng" && Path.GetFileNameWithoutExtension(f: string) = nombre)
                    let! sng =
                        async {
                            use! s = psarc.GetEntryStream(sngRuta) |> Async.AwaitTask
                            return! SNG.fromStream s plataforma
                        }
                    let xml = Rocksmith2014.Conversion.ConvertInstrumental.sngToXml b.Atributos sng
                    xml.Save(Path.Combine(carpeta, "bass_RS2.xml"))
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
                    File.WriteAllText(Path.Combine(carpeta, "info.json"), JsonSerializer.Serialize(datos b))
                    return carpeta
                }
                |> Async.Catch
            match resultado with
            | Choice1Of2 carpeta ->
                bien <- bien + 1
                printfn "EXTRAIDA %s" carpeta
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
          Modo = "compilar"; Claves = [] }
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
            elif extraer o.Proyecto o.Salida o.Claves |> Async.RunSynchronously then 0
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
