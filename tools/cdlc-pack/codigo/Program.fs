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
                        printfn "VERIF %s niveles=%d frases=%d secciones=%d notas_max=%d notas_nivel0=%d notas_puntuables=%.0f iteraciones_con_dd=%d/%d afinacion=%A duracion=%.1f"
                            (Path.GetFileNameWithoutExtension sngName) sng.Levels.Length sng.Phrases.Length
                            sng.Sections.Length notasMax sng.Levels[0].Notes.Length sng.MetaData.MaxNotesAndChords
                            conHeroe sng.PhraseIterations.Length sng.MetaData.Tuning sng.MetaData.SongLength
            with ex ->
                printfn "VERIF error=%s" ex.Message
        return rutas
    }

// ---------------------------------------------------------------- bass arrangements of a .psarc
/// The main bass arrangement of every song in the package: (manifest file, attributes). A package from the
/// game (songs.psarc) holds many songs; a DLC or CDLC, one.
let leerBajos (psarc: PSARC) =
    async {
        let! manifiestos =
            psarc.Manifest
            |> List.filter (fun f -> f.StartsWith "manifests" && f.EndsWith ".json")
            |> List.map (fun f ->
                async {
                    use! s = psarc.GetEntryStream(f) |> Async.AwaitTask
                    let! m = (Manifest.fromJsonStream s).AsTask() |> Async.AwaitTask
                    return f, Manifest.getSingletonAttributes m
                }
                |> Async.Catch)
            |> Async.Sequential
        return
            manifiestos
            |> Array.choose (function Choice1Of2 x -> Some x | Choice2Of2 _ -> None)
            |> Array.filter (fun (_, a) ->
                a.ArrangementName = "Bass"
                && (a.ArrangementProperties |> Option.map (fun p -> p.represent = 1uy) |> Option.defaultValue true))
            |> Array.distinctBy (fun (_, a) -> a.DLCKey)
    }

let private datos (a: Attributes) =
    {| key = a.DLCKey
       artist = a.ArtistName
       title = a.SongName
       album = a.AlbumName
       year = a.SongYear |> Option.ofNullable |> Option.defaultValue 0
       tuning = a.Tuning |> Option.map (fun t -> t.ToArray()) |> Option.defaultValue [||]
       cents = a.CentOffset |> Option.ofNullable |> Option.defaultValue 0.0
       song_length = a.SongLength |> Option.ofNullable |> Option.defaultValue 0.0f |}

/// One line per song with a bass arrangement: "CANCION {json}".
let listar (ruta: string) =
    async {
        use psarc = PSARC.OpenFile(ruta)
        let! bajos = leerBajos psarc
        for (_, a) in bajos do
            printfn "CANCION %s" (JsonSerializer.Serialize(datos a))
        printfn "TOTAL %d" bajos.Length
    }

/// For each chosen song, a folder named after its DLC key with bass_RS2.xml (the arrangement converted from the
/// SNG, every difficulty level), audio.ogg (the song audio) and info.json. "EXTRAIDA <folder>" or
/// "ERROR <key> <message>" per song.
let extraer (ruta: string) (salida: string) (claves: string list) =
    async {
        let plataforma = Platform.fromPackageFileName ruta
        use psarc = PSARC.OpenFile(ruta)
        let contenido = psarc.Manifest
        let! bajos = leerBajos psarc
        let elegidos = bajos |> Array.filter (fun (_, a) -> claves.IsEmpty || List.contains a.DLCKey claves)
        let mutable bien = 0
        for (manifiesto, a) in elegidos do
            let! resultado =
                async {
                    let carpeta = Directory.CreateDirectory(Path.Combine(salida, StringValidator.fileName a.DLCKey)).FullName
                    let nombre = Path.GetFileNameWithoutExtension(manifiesto: string)
                    let sngRuta =
                        contenido |> List.find (fun f -> f.EndsWith ".sng" && Path.GetFileNameWithoutExtension(f: string) = nombre)
                    let! sng =
                        async {
                            use! s = psarc.GetEntryStream(sngRuta) |> Async.AwaitTask
                            return! SNG.fromStream s plataforma
                        }
                    let xml = Rocksmith2014.Conversion.ConvertInstrumental.sngToXml (Some a) sng
                    xml.Save(Path.Combine(carpeta, "bass_RS2.xml"))
                    let banco = contenido |> List.find (fun f -> f.EndsWith(a.SongBank: string))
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
                    File.WriteAllText(Path.Combine(carpeta, "info.json"), JsonSerializer.Serialize(datos a))
                    return carpeta
                }
                |> Async.Catch
            match resultado with
            | Choice1Of2 carpeta ->
                bien <- bien + 1
                printfn "EXTRAIDA %s" carpeta
            | Choice2Of2 ex ->
                printfn "ERROR %s %s" a.DLCKey (ex.Message.Replace('\n', ' '))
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
