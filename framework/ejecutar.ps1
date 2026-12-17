
param(
    [string]$config = "",
    [string]$fases = "",
    [string]$corrida = "",
    [switch]$rapido,
    [switch]$continuar,
    [switch]$conservar,
    [string]$instancias = "",
    [string]$etiqueta = ""
)

$aqui = $PSScriptRoot
$raizAuto = Split-Path $aqui -Parent
if (-not $config) { $config = Join-Path $aqui "config.json" }
$cfg = [IO.File]::ReadAllText($config, [Text.Encoding]::UTF8) | ConvertFrom-Json
$base = $cfg.graphdb.url
$bin = $cfg.graphdb.bin
$homeG = $cfg.graphdb.home
$pre = $cfg.prefijo_repos
$listaFases = @((($(if ($fases) { $fases } else { $cfg.fases })) -split ",") | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$rep = if ($rapido) { $cfg.repeticiones_rapido } else { $cfg.repeticiones }
$inv = [Globalization.CultureInfo]::InvariantCulture
$utf = New-Object Text.UTF8Encoding $false
$rng = New-Object System.Random([int]$cfg.semilla)
$tmp = Join-Path $env:TEMP "monitoreo_auto_resp.txt"
$E22 = "<http://erlangen-crm.org/170309/E22_Man-Made_Object>"

if ($corrida -eq "ultima") { $u = Get-ChildItem (Join-Path $raizAuto "resultados") -Directory -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1; if ($u) { $corrida = $u.Name } else { $corrida = "" } }
if ($continuar -and -not $corrida) { Write-Error "Para -continuar hace falta una corrida existente (-corrida <carpeta> o -corrida ultima)"; exit 1 }
if ($corrida) { $out = Join-Path $raizAuto "resultados\$corrida" }
else { $out = Join-Path $raizAuto ("resultados\" + (Get-Date -Format "yyyy-MM-dd_HHmm") + $(if ($rapido) { "_rapido" } else { "" }) + $(if ($etiqueta) { "_" + $etiqueta } else { "" })) }
if (-not $out) { Write-Error "No se pudo determinar la carpeta de resultados"; exit 1 }
if ($continuar -and -not (Test-Path $out)) { Write-Error "No existe la corrida $out"; exit 1 }
New-Item -ItemType Directory -Force -Path $out, "$out\crudo", "$out\config_repos" | Out-Null
if (-not ($continuar -and (Test-Path (Join-Path $out "config_usada.json")))) { Copy-Item $config (Join-Path $out "config_usada.json") -Force }
$hechas = if ($continuar -and (Test-Path (Join-Path $out "fases.csv"))) { @(Import-Csv (Join-Path $out "fases.csv") | ForEach-Object { $_.fase }) } else { @() }
if ($continuar) { $listaFases = @($listaFases | Where-Object { $_ -in @("limpiar", "excel") -or $hechas -notcontains $_ }) }
function Apartar($rel) { $p = Join-Path $out $rel; if (Test-Path $p) { Move-Item $p ($p -replace "\.csv$", (".incompleto_" + (Get-Date -Format "yyyyMMdd_HHmm") + ".csv")) } }

try {
    Add-Type -Namespace Monitoreo -Name Energia -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);' -ErrorAction Stop
    [void][Monitoreo.Energia]::SetThreadExecutionState([uint32]"0x80000001")
} catch { }

function Aviso($t) { Write-Host ("   ! " + $t) -ForegroundColor Yellow }
function Paso($t) { Write-Host $t -ForegroundColor Cyan }
function AHash($o) { $h = @{}; if ($o) { foreach ($p in $o.PSObject.Properties) { $h[$p.Name] = [string]$p.Value } }; return $h }
function Escribir($ruta, $filas) {
    $filas = @($filas); if ($filas.Count -eq 0) { return }
    if (Test-Path $ruta) { $filas | Export-Csv $ruta -Append -NoTypeInformation -Encoding UTF8 } else { $filas | Export-Csv $ruta -NoTypeInformation -Encoding UTF8 }
}
function Barajar($lista) { return @($lista | Sort-Object { $rng.NextDouble() }) }
function Mediana($xs) { $s = @($xs | Sort-Object); $n = $s.Count; if ($n -eq 0) { return "" }; if ($n % 2) { return $s[[int][math]::Floor($n / 2)] } else { return ($s[$n / 2 - 1] + $s[$n / 2]) / 2 } }

function Ruta($r) { if ([IO.Path]::IsPathRooted($r)) { return $r } else { return [IO.Path]::GetFullPath((Join-Path $aqui $r)) } }
$dDatos = Ruta $cfg.datos.carpeta
$fOnt = @(Get-ChildItem (Join-Path $dDatos $cfg.datos.ontologia) -Filter *.ttl -ErrorAction SilentlyContinue | Sort-Object Name)
if ($instancias) { $cfg.datos.instancias = $instancias }
$fIns = @(Get-ChildItem (Join-Path $dDatos $cfg.datos.instancias) -Filter *.ttl -ErrorAction SilentlyContinue | Sort-Object Name)
function NombreGrafo($s) { return $cfg.datos.prefijo_grafo + (($s.ToLower()) -replace '[^a-z0-9_]+', '_') }
$capas = @()
foreach ($f in $fOnt) {
    $g = if ($fOnt.Count -eq 1) { NombreGrafo "ontologia" } else { NombreGrafo ("ontologia_" + $f.BaseName) }
    $capas += [PSCustomObject]@{ archivo = $f.Name; ruta = $f.FullName; tipo = "ontologia"; grafo = $g; bytes = $f.Length }
}
foreach ($f in $fIns) { $capas += [PSCustomObject]@{ archivo = $f.Name; ruta = $f.FullName; tipo = "instancias"; grafo = (NombreGrafo $f.BaseName); bytes = $f.Length } }

function Pedir($url, $tipo, $archivo, $aceptar = "text/csv", $maxSeg = 3600) {
    $r = & curl.exe -s -o $tmp -w "%{http_code} %{time_total}" --max-time $maxSeg -X POST $url `
            -H "Accept: $aceptar" -H "Content-Type: $tipo" --data-binary ("@" + $archivo)
    $p = "$r" -split " "
    $t = 0.0; [void][double]::TryParse($p[1], [Globalization.NumberStyles]::Float, $inv, [ref]$t)
    return [PSCustomObject]@{ codigo = $p[0]; ms = [math]::Round($t * 1000, 3) }
}
function Sparql($repo, $q) {
    $f = Join-Path $env:TEMP "monitoreo_auto_q.rq"; [IO.File]::WriteAllText($f, $q, $utf)
    $r = Pedir "$base/repositories/$repo" "application/sparql-query; charset=UTF-8" $f
    if ($r.codigo -ne "200") { return @() }
    return @(Import-Csv $tmp -Encoding UTF8)
}
function Contadores {
    $t = & curl.exe -s "$base/rest/monitor/structures"; $h = 0; $m = 0
    foreach ($l in $t) {
        if ($l -match "^graphdb_cache_hit ") { $h = [double](($l -split " ")[1]) }
        if ($l -match "^graphdb_cache_miss ") { $m = [double](($l -split " ")[1]) }
    }
    return @($h, $m)
}
$script:timeoutQ = if ($cfg.timeout_consulta_s) { [int]$cfg.timeout_consulta_s } else { 120 }
function Vivo { try { Invoke-RestMethod "$base/rest/repositories" -TimeoutSec 20 | Out-Null; return $true } catch { return $false } }
function Recuperar($motivo) {
    Aviso ("GraphDB no responde (" + $motivo + "). Reiniciando...")
    Escribir (Join-Path $out "incidentes.csv") ([PSCustomObject]@{ fecha = (Get-Date -Format "yyyy-MM-dd HH:mm:ss"); motivo = $motivo })
    Apagar; Start-Sleep 3; Prender
}
function Medir($repo, $q) {
    $c0 = Contadores
    $r = Pedir "$base/repositories/$repo" "application/sparql-query; charset=UTF-8" $q.FullName "text/csv" $script:timeoutQ
    if ($r.codigo -eq "000" -and -not (Vivo)) { Recuperar ("consulta " + $q.BaseName + " en " + $repo); Listo $repo | Out-Null }
    $c1 = Contadores
    $lin = if (Test-Path $tmp) { @(Get-Content $tmp -Encoding UTF8 | Where-Object { $_.Trim() -ne "" }) } else { @() }
    $res = if ($r.codigo -ne "200") { "error" } elseif ($q.BaseName -match "_filas") { $lin.Count - 1 } elseif ($lin.Count -ge 2 -and $lin[0] -match "^n$") { $lin[1].Trim('"') } else { $lin.Count - 1 }
    return [PSCustomObject]@{ codigo = $r.codigo; ms = $r.ms; paginas = ($c1[0] - $c0[0]) + ($c1[1] - $c0[1]); miss = $c1[1] - $c0[1]; filas = $lin.Count - 1; resultado = $res }
}
function Listo($repo) {
    $f = Join-Path $env:TEMP "monitoreo_auto_ask.rq"; [IO.File]::WriteAllText($f, "ASK {}")
    for ($i = 0; $i -lt 90; $i++) {
        if ((Pedir "$base/repositories/$repo" "application/sparql-query" $f "application/sparql-results+json" 30).codigo -eq "200") { return $true }
        Start-Sleep 2
    }
    return $false
}
function Repos { try { return @((Invoke-RestMethod "$base/rest/repositories" -TimeoutSec 10).id) } catch { return @() } }
function Borrar($repo) { if ((Repos) -contains $repo) { & curl.exe -s -o NUL -X DELETE "$base/rest/repositories/$repo" } }
function Crear($repo, $cambio) {
    $c = Invoke-RestMethod "$base/rest/repositories/default-config/graphdb"
    $c.id = $repo; $c.title = "CURIOCITY monitoreo automatizado $repo"; $c.params.id.value = $repo; $c.params.title.value = $c.title
    $v = AHash $cfg.referencia; foreach ($k in $cambio.Keys) { $v[$k] = $cambio[$k] }
    foreach ($k in $v.Keys) {
        if ($c.params.PSObject.Properties.Name -contains $k) { $c.params.$k.value = [string]$v[$k] } else { throw "GraphDB no conoce el parametro $k" }
    }
    $sw = [Diagnostics.Stopwatch]::StartNew()
    Invoke-RestMethod -Method Post -Uri "$base/rest/repositories" -ContentType "application/json; charset=utf-8" `
        -Body ([Text.Encoding]::UTF8.GetBytes(($c | ConvertTo-Json -Depth 8))) | Out-Null
    if (-not (Listo $repo)) { throw "el repositorio no respondio despues de crearlo" }
    $sw.Stop()
    Invoke-RestMethod "$base/rest/repositories/$repo" | ConvertTo-Json -Depth 8 | Out-File (Join-Path $out "config_repos\$repo.json") -Encoding utf8
    return $sw.ElapsedMilliseconds
}
function CargarArchivo($repo, $ruta, $grafo) {
    $tipo = if ($ruta -like "*.nt") { "application/n-triples" } else { "text/turtle" }
    $r = Pedir "$base/repositories/$repo/statements?context=%3C$([uri]::EscapeDataString($grafo))%3E" $tipo $ruta "*/*" 7200
    if ($r.codigo -notlike "2*") {
        if (-not (Vivo)) { Recuperar ("carga de " + (Split-Path $ruta -Leaf) + " en " + $repo) }
        throw ("la carga de " + (Split-Path $ruta -Leaf) + " respondio " + $r.codigo)
    }
    return $r.ms
}
function Cargar($repo) {
    $ms = 0
    foreach ($c in $capas) { $ms += CargarArchivo $repo $c.ruta $c.grafo }
    return [math]::Round($ms)
}
function Tamano($repo) { try { return Invoke-RestMethod "$base/rest/repositories/$repo/size" -TimeoutSec 120 } catch { return $null } }
function Disco($repo) {
    $d = Join-Path $homeG "data\repositories\$repo"
    if (Test-Path $d) { return [math]::Round((Get-ChildItem $d -Recurse -File | Measure-Object Length -Sum).Sum / 1MB, 2) } else { return "" }
}
function Asentar($repo) {
    & curl.exe -s -o NUL -X POST "$base/rest/repositories/$repo/restart" | Out-Null
    Start-Sleep 2; Listo $repo | Out-Null
}
function PartesDisco($repo) {
    $h = [ordered]@{ tripletas_mb = 0.0; contexto_mb = 0.0; lista_predicados_mb = 0.0; literales_mb = 0.0; fts_mb = 0.0; conector_lucene_mb = 0.0; diccionario_mb = 0.0; historial_mb = 0.0; otros_mb = 0.0 }
    $d = Join-Path $homeG "data\repositories\$repo"
    if (-not (Test-Path $d)) { return $h }
    foreach ($f in (Get-ChildItem $d -Recurse -File)) {
        $rel = $f.FullName.Substring($d.Length + 1) -replace '^storage\\', ''
        $top = ($rel -split '\\')[0]
        $k = switch -Regex ($top) {
            '^(pso|pos|psot|post)(\.index)?$' { "tripletas_mb"; break }
            '^c(pso|pos|psot|post)' { "contexto_mb"; break }
            '^predLists' { "lista_predicados_mb"; break }
            '^literals-index' { "literales_mb"; break }
            'fts|full-?text' { "fts_mb"; break }
            '^lucene' { "conector_lucene_mb"; break }
            '^(entities|classes|predicates)' { "diccionario_mb"; break }
            '^history' { "historial_mb"; break }
            default { "otros_mb" }
        }
        $h[$k] += $f.Length
    }
    foreach ($k in @($h.Keys)) { $h[$k] = [math]::Round($h[$k] / 1MB, 2) }
    return $h
}
function FilaEspacio($repo, $variante, $extra) {
    $vivo = Disco $repo
    Asentar $repo
    $s = Tamano $repo
    $f = [ordered]@{}
    if ($extra) { foreach ($k in $extra.Keys) { $f[$k] = $extra[$k] } }
    $f.repo = $repo; $f.variante = $variante
    $f.explicitas_wb = if ($s) { $s.explicit } else { "" }; $f.total_wb = if ($s) { $s.total } else { "" }
    $f.disco_mb = Disco $repo; $f.disco_sin_asentar_mb = $vivo
    $p = PartesDisco $repo; foreach ($k in $p.Keys) { $f[$k] = $p[$k] }
    return [PSCustomObject]$f
}
function Estado($momento) {
    $os = Get-CimInstance Win32_OperatingSystem
    $cpu = (Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average
    $java = Get-CimInstance Win32_Process -Filter "Name='java.exe'" | Where-Object { $_.CommandLine -like "*$homeG*" } | Select-Object -First 1
    $top = Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 8 | ForEach-Object { "{0}({1:N0}MB)" -f $_.ProcessName, ($_.WorkingSet64 / 1MB) }
    Escribir (Join-Path $out "sistema.csv") ([PSCustomObject]@{ fecha = (Get-Date -Format "yyyy-MM-dd HH:mm:ss"); momento = $momento; cpu_pct = $cpu
        ram_libre_mb = [math]::Round($os.FreePhysicalMemory / 1KB); ram_total_mb = [math]::Round($os.TotalVisibleMemorySize / 1KB); procesos = (Get-Process).Count
        graphdb_mb = if ($java) { [math]::Round((Get-Process -Id $java.ProcessId).WorkingSet64 / 1MB) } else { "" }; mas_memoria = ($top -join "; ") })
}
function Apagar {
    Get-CimInstance Win32_Process -Filter "Name='java.exe'" | Where-Object { $_.CommandLine -like "*$homeG*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
    for ($i = 0; $i -lt 30; $i++) { try { Invoke-RestMethod "$base/rest/repositories" -TimeoutSec 2 | Out-Null; Start-Sleep 1 } catch { return } }
}
function Prender($cacheMb = 0) {
    $a = @("-Dgraphdb.home=$homeG"); if ($cacheMb -gt 0) { $a += "-Dgraphdb.page.cache.size=${cacheMb}m" }
    Start-Process -FilePath (Join-Path $bin "graphdb.cmd") -ArgumentList $a -WorkingDirectory $bin -WindowStyle Minimized
    for ($i = 0; $i -lt 120; $i++) { Start-Sleep 2; try { Invoke-RestMethod "$base/rest/repositories" -TimeoutSec 3 | Out-Null; return } catch { } }
    throw "GraphDB no prendio en 4 minutos"
}

function Renderizar($vars) {
    $src = Join-Path $aqui "consultas"
    foreach ($f in (Get-ChildItem $src -Recurse -Filter *.rq)) {
        $t = [IO.File]::ReadAllText($f.FullName, [Text.Encoding]::UTF8)
        foreach ($k in $vars.Keys) { $t = $t.Replace("{{" + $k + "}}", [string]$vars[$k]) }
        $dst = Join-Path (Join-Path $out "consultas") $f.FullName.Substring($src.Length).TrimStart("\")
        New-Item -ItemType Directory -Force -Path (Split-Path $dst) | Out-Null
        [IO.File]::WriteAllText($dst, $t, $utf)
    }
}
function Info($q) {
    $n = $q.BaseName
    if ($n -match "^Q(\d)_(\w+)$") { return @{ consulta = "Q" + $matches[1]; metodo = $matches[2]; grupo = "texto" } }
    if ($n -match "^WT_(\w+)$") { return @{ consulta = "WT"; metodo = $matches[1]; grupo = "texto_watdiv" } }
    if ($n -match "^W_([LSFC])\d") { return @{ consulta = $n; metodo = "sparql"; grupo = "watdiv_" + $matches[1] } }
    if ($n -match "^([BMA])\d") { return @{ consulta = $n; metodo = "sparql"; grupo = @{ B = "baja"; M = "media"; A = "alta" }[$matches[1]] } }
    return @{ consulta = $n; metodo = "sparql"; grupo = "dirigida" }
}
$vEst = @($cfg.variantes_estudio)
function IdEst($v) { return $pre + $v.repo }
function Tareas($soloRepos = $null) {
    $dq = Join-Path $out "consultas"
    $pool = @(Get-ChildItem (Join-Path $dq "complejidad") -Filter *.rq | Sort-Object Name)
    $nd = @($vEst | ForEach-Object { $_.dirigidas } | Where-Object { $_ } | Sort-Object -Unique)
    $dir = @($nd | ForEach-Object { Get-Item (Join-Path $dq "opciones\$_.rq") })
    $tex = @(Get-ChildItem (Join-Path $dq "texto") -Filter *.rq | Sort-Object Name)
    $t = New-Object System.Collections.ArrayList
    foreach ($v in $vEst) {
        if ($soloRepos -and ($soloRepos -notcontains $v.repo)) { continue }
        $qs = if ($v.repo -eq "texto") { $tex } else { $pool + $dir }
        foreach ($q in $qs) { [void]$t.Add([PSCustomObject]@{ repo = (IdEst $v); variante = $v.nombre; q = $q }) }
    }
    return $t
}
function Fila($estado, $ronda, $orden, $t, $m) {
    $i = Info $t.q
    return [PSCustomObject]@{ estado = $estado; ronda = $ronda; orden = $orden; repo = $t.repo; variante = $t.variante; consulta = $i.consulta
        metodo = $i.metodo; grupo = $i.grupo; ms = $m.ms; paginas = $m.paginas; miss = $m.miss; filas = $m.filas; resultado = $m.resultado; codigo = $m.codigo }
}
function Rondas($estado, $tareas, $calent, $n, $archivo) {
    for ($i = 0; $i -lt $calent; $i++) { foreach ($t in $tareas) { Medir $t.repo $t.q | Out-Null } }
    for ($r = 1; $r -le $n; $r++) {
        $filas = New-Object System.Collections.ArrayList; $o = 0
        foreach ($t in (Barajar $tareas)) { $o++; [void]$filas.Add((Fila $estado $r $o $t (Medir $t.repo $t.q))) }
        Escribir $archivo $filas
        Write-Progress -Activity $estado -Status "ronda $r de $n" -PercentComplete ($r * 100 / $n)
    }
    Write-Progress -Activity $estado -Completed
}

function Fase($nombre) { $script:faseNombre = $nombre; $script:faseIni = Get-Date; Paso ("`n== " + $nombre + "  (" + (Get-Date -Format "HH:mm") + ")"); Estado ($nombre + "_inicio") }
function FinFase {
    Estado ($script:faseNombre + "_fin")
    Escribir (Join-Path $out "fases.csv") ([PSCustomObject]@{ fase = $script:faseNombre; inicio = $script:faseIni.ToString("yyyy-MM-dd HH:mm:ss")
        fin = (Get-Date -Format "yyyy-MM-dd HH:mm:ss"); minutos = [math]::Round(((Get-Date) - $script:faseIni).TotalMinutes, 1) })
}

Paso "MONITOREO AUTOMATIZADO - CURIOCITY"
Write-Output ("resultados en: " + $out)
if ($capas.Count -eq 0 -or $fIns.Count -eq 0) { Write-Error "No hay archivos .ttl en $dDatos\$($cfg.datos.instancias)"; exit 1 }
Write-Output ("dataset: {0} archivo(s) de ontologia y {1} de instancias, {2:N2} MB" -f $fOnt.Count, $fIns.Count, (($capas | Measure-Object bytes -Sum).Sum / 1MB))
$py = $null
foreach ($c in @("py", "python", "python3")) {
    if (-not (Get-Command $c -ErrorAction SilentlyContinue)) { continue }
    try { $v = & $c -c "import sys; print(sys.version_info[0])" 2>$null; if ("$v".Trim() -eq "3") { $py = $c; break } } catch { }
}
if (-not $py) { Write-Error "Falta Python 3 (https://www.python.org)"; exit 1 }
$faltan = & $py -c "import importlib.util as u; print(' '.join(m for m in ['numpy','scipy','pandas','matplotlib','openpyxl','rdflib'] if u.find_spec(m) is None))"
if ("$faltan".Trim()) { Write-Output "instalando librerias de Python: $faltan"; & $py -m pip install --quiet ("$faltan".Trim() -split " ") }
if (-not (Test-Path (Join-Path $bin "graphdb.cmd"))) { Write-Error "No encuentro GraphDB en $bin (revisar config.json)"; exit 1 }
if (@(Repos).Count -eq 0) { try { Invoke-RestMethod "$base/rest/repositories" -TimeoutSec 3 | Out-Null } catch { Write-Output "prendiendo GraphDB..."; Prender } }
if ($continuar -and $listaFases -notcontains "preparar" -and @($listaFases | Where-Object { $_ -in "caliente", "cache", "frio" }).Count) {
    $rr = Repos; if (@($vEst | Where-Object { $rr -notcontains (IdEst $_) }).Count) { Aviso "faltan repositorios del estudio: se vuelve a correr preparar"; $listaFases = @("preparar") + $listaFases }
}
if ($continuar) { Write-Output ("continuando la corrida " + $corrida + "; fases ya terminadas: " + $(if ($hechas.Count) { $hechas -join ", " } else { "ninguna" })) }
Write-Output ("fases: " + ($listaFases -join ", ") + $(if ($rapido) { "   (modo rapido)" } else { "" }))

$varsArch = Join-Path $out "variables.json"
if ($listaFases -contains "preparar") {
    Fase "preparar"; foreach ($a in "preparacion.csv", "verificacion.csv", "dataset_archivos.csv", "dataset_grafos.csv", "espacio.csv") { Apartar $a }
    Escribir (Join-Path $out "dataset_archivos.csv") ($capas | ForEach-Object { [PSCustomObject]@{ archivo = $_.archivo; tipo = $_.tipo; grafo = $_.grafo; bytes = $_.bytes; mb = [math]::Round($_.bytes / 1MB, 3) } })
    [IO.File]::WriteAllText((Join-Path $out "datos_usados.txt"), [IO.Path]::GetFullPath((Join-Path $dDatos $cfg.datos.instancias)), $utf)
    $vars = @{}; foreach ($p in $cfg.texto.PSObject.Properties) { $vars[$p.Name] = $p.Value }; foreach ($p in $cfg.umbrales.PSObject.Properties) { $vars[$p.Name] = $p.Value }
    foreach ($v in $vEst) {
        $id = IdEst $v; Write-Output ("   " + $id + " (" + $v.nombre + ")")
        Borrar $id
        $cms = Crear $id (AHash $v.cambio)
        $ms = Cargar $id
        if ($v.repo -eq "ref") {
            $pz = @(Sparql $id "SELECT ?g (COUNT(DISTINCT ?p) AS ?n) WHERE { GRAPH ?g { ?p a $E22 } } GROUP BY ?g ORDER BY DESC(?n)")
            $tr = @(Sparql $id "SELECT ?g (COUNT(*) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } } GROUP BY ?g")
            Escribir (Join-Path $out "dataset_grafos.csv") ($capas | ForEach-Object { $g = $_.grafo
                [PSCustomObject]@{ archivo = $_.archivo; grafo = $g; triples = (($tr | Where-Object { $_.g -eq $g }).n); piezas = [int](($pz | Where-Object { $_.g -eq $g }).n) } })
            $vars["GRAFO"] = if ($pz.Count) { $pz[0].g } else { $capas[-1].grafo }
            $pi = @(Sparql $id "SELECT ?p WHERE { GRAPH <$($vars['GRAFO'])> { ?p a $E22 } } ORDER BY ?p LIMIT 1")
            $vars["PIEZA"] = if ($pi.Count) { "<" + $pi[0].p + ">" } else { Aviso "no hay piezas E22 en los datos"; "<urn:sin:pieza>" }
            [IO.File]::WriteAllText($varsArch, ($vars | ConvertTo-Json), $utf)
            Renderizar $vars
            Write-Output ("      grafo de prueba: " + $vars["GRAFO"] + "   pieza de prueba: " + $vars["PIEZA"])
        }
        $s = Tamano $id
        $exp = (Sparql $id "SELECT (COUNT(*) AS ?n) FROM <http://www.ontotext.com/explicit> WHERE { ?s ?p ?o }").n
        $tot = (Sparql $id "SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }").n
        $npz = (Sparql $id "SELECT (COUNT(DISTINCT ?p) AS ?n) WHERE { ?p a $E22 }").n
        $cms2 = ""
        if ($v.repo -eq "texto") {
            $cms2 = (Pedir "$base/repositories/$id/statements" "application/sparql-update" (Join-Path $out "consultas\conector_lucene.rq") "*/*" 3600).ms
        }
        $fe = FilaEspacio $id $v.nombre $null
        Escribir (Join-Path $out "espacio.csv") $fe
        Escribir (Join-Path $out "preparacion.csv") ([PSCustomObject]@{ repo = $id; variante = $v.nombre; cambio = ((AHash $v.cambio).GetEnumerator() | ForEach-Object { $_.Key + "=" + $_.Value }) -join "; "
            crear_ms = $cms; carga_ms = $ms; explicitas_wb = $s.explicit; deducidas_wb = $s.inferred; total_wb = $s.total
            explicitas = $exp; total = $tot; piezas = $npz; disco_mb = $fe.disco_mb; conector_lucene_ms = $cms2; conector_lucene_mb = $(if ($v.repo -eq "texto") { $fe.conector_lucene_mb } else { "" }) })
        Write-Output ("      carga {0} ms, {1} explicitas, {2} totales, {3} piezas" -f $ms, $exp, $tot, $npz)
    }
    $ver = foreach ($t in (Tareas)) { $m = Medir $t.repo $t.q; $i = Info $t.q
        [PSCustomObject]@{ repo = $t.repo; consulta = $i.consulta; metodo = $i.metodo; grupo = $i.grupo; filas = $m.filas; resultado = $m.resultado; codigo = $m.codigo } }
    Escribir (Join-Path $out "verificacion.csv") $ver
    foreach ($g in ($ver | Where-Object { $_.grupo -eq "texto" } | Group-Object consulta)) {
        if (@($g.Group.filas | Select-Object -Unique).Count -gt 1) { Aviso ("{0}: los metodos de texto no devuelven lo mismo ({1})" -f $g.Name, (($g.Group | ForEach-Object { $_.metodo + "=" + $_.filas }) -join ", ")) }
    }
    $dCal = Join-Path $out "calidad"; New-Item -ItemType Directory -Force -Path $dCal | Out-Null
    $refCal = if ($cfg.calidad -and $cfg.calidad.referencia) { $cfg.calidad.referencia } else { "reales" }
    $dRef = [IO.Path]::GetFullPath((Join-Path $dDatos $refCal))
    $dUs = [IO.Path]::GetFullPath((Join-Path $dDatos $cfg.datos.instancias))
    $idRef = IdEst ($vEst | Where-Object { $_.repo -eq "ref" } | Select-Object -First 1)
    $idReal = $idRef; $temporal = $false
    if ($dRef -ne $dUs -and (Test-Path $dRef)) {
        $idReal = $pre + "calidad_reales"; $temporal = $true
        Write-Output ("   " + $idReal + " (datos de referencia para la calidad: " + $refCal + ")")
        Borrar $idReal; Crear $idReal @{} | Out-Null
        foreach ($c in ($capas | Where-Object { $_.tipo -eq "ontologia" })) { CargarArchivo $idReal $c.ruta $c.grafo | Out-Null }
        foreach ($f in (Get-ChildItem $dRef -Filter *.ttl | Sort-Object Name)) { CargarArchivo $idReal $f.FullName (NombreGrafo $f.BaseName) | Out-Null }
    }
    foreach ($qc in (Get-ChildItem (Join-Path $aqui "consultas\calidad") -Filter *.rq -ErrorAction SilentlyContinue)) {
        foreach ($par in @(@($idRef, ""), @($idReal, "real_"))) {
            $rc = Pedir "$base/repositories/$($par[0])`?infer=false" "application/sparql-query; charset=UTF-8" $qc.FullName "text/csv" 1800
            if ($rc.codigo -eq "200") { Copy-Item $tmp (Join-Path $dCal ($par[1] + $qc.BaseName + ".csv")) -Force } else { Aviso ("calidad " + $qc.BaseName + " respondio " + $rc.codigo) }
        }
    }
    $cr = foreach ($t in (Tareas @("ref", "texto"))) {
        $i = Info $t.q
        if ($t.repo -ne $idRef -and $i.metodo -ne "filter") { continue }
        $m = Medir $idReal $t.q
        [PSCustomObject]@{ consulta = $i.consulta; metodo = $i.metodo; grupo = $i.grupo; filas = $m.filas; resultado = $m.resultado; codigo = $m.codigo }
    }
    Escribir (Join-Path $dCal "consultas_reales.csv") $cr
    if ($temporal) { Borrar $idReal }
    Write-Output ("   calidad de los datos: comparada contra " + $refCal)
    FinFase
} elseif (Test-Path $varsArch) {
    $o = [IO.File]::ReadAllText($varsArch, [Text.Encoding]::UTF8) | ConvertFrom-Json; $vars = AHash $o; Renderizar $vars
} elseif ($cfg.escala.fuente -eq "curiocity" -and -not @($listaFases | Where-Object { $_ -notin "escala", "limpiar", "excel", "comparar" }).Count) {
    $vars = @{}; foreach ($p in $cfg.texto.PSObject.Properties) { $vars[$p.Name] = $p.Value }; foreach ($p in $cfg.umbrales.PSObject.Properties) { $vars[$p.Name] = $p.Value }
    Renderizar $vars
} else {
    Write-Error "Falta la fase preparar (no existe $varsArch). Usar -corrida con una corrida que ya la tenga."; exit 1
}

if ($listaFases -contains "opciones") {
    Fase "opciones"; Apartar "opciones_repos.csv"; Apartar "crudo\opciones.csv"
    $qOpc = @(Get-ChildItem (Join-Path $out "consultas\opciones") -Filter *.rq | Sort-Object Name)
    $ins = Join-Path $env:TEMP "monitoreo_auto_insert.ru"
    [IO.File]::WriteAllText($ins, "INSERT DATA { GRAPH <urn:prueba:escritura> {`n" + ((1..100 | ForEach-Object { "<urn:prueba:pieza$_> a $E22 ; <http://www.w3.org/2000/01/rdf-schema#label> `"pieza de prueba $_`" ." }) -join "`n") + "`n} }", $utf)
    $drop = Join-Path $env:TEMP "monitoreo_auto_drop.ru"; [IO.File]::WriteAllText($drop, "DROP SILENT GRAPH <urn:prueba:escritura>", $utf)
    $k = 0; $nv = @($cfg.variantes_opciones).Count
    foreach ($v in $cfg.variantes_opciones) {
        $k++; $id = $pre + "op_" + $v.id; $cambio = AHash $v.cambio
        $txt = if ($cambio.Count) { ($cambio.GetEnumerator() | Sort-Object Key | ForEach-Object { $_.Key + "=" + $_.Value }) -join "; " } else { "ninguno (referencia)" }
        Write-Output ("   [{0}/{1}] {2} {3}" -f $k, $nv, $v.id, $v.nombre)
        $fila = [ordered]@{ id = $v.id; grupo = $v.grupo; variante = $v.nombre; cambio = $txt; crear_ms = ""; carga_ms = ""; explicitas_wb = ""; deducidas_wb = ""; total_wb = ""
            explicitas = ""; total = ""; disco_mb = ""; disco_asentado = "si"; insertar_ms = ""; borrar_ms = ""; nota = "" }
        Borrar $id
        try { $fila.crear_ms = Crear $id $cambio } catch { $fila.nota = "no se pudo crear: " + $_.Exception.Message; Aviso $fila.nota; Escribir (Join-Path $out "opciones_repos.csv") ([PSCustomObject]$fila); Borrar $id; continue }
        if ($cambio["readOnly"] -eq "true") {
            $fila.nota = "escritura rechazada con HTTP " + (Pedir "$base/repositories/$id/statements" "application/sparql-update" $ins "*/*").codigo
            Escribir (Join-Path $out "opciones_repos.csv") ([PSCustomObject]$fila); if (-not $conservar) { Borrar $id }; continue
        }
        try { $fila.carga_ms = Cargar $id } catch { $fila.nota = $_.Exception.Message; Aviso $fila.nota; Escribir (Join-Path $out "opciones_repos.csv") ([PSCustomObject]$fila); if (-not $conservar) { Borrar $id }; continue }
        $crudo = New-Object System.Collections.ArrayList
        foreach ($q in $qOpc) {
            for ($i = 0; $i -lt 2; $i++) { Medir $id $q | Out-Null }
            for ($i = 1; $i -le [int]$rep.opciones; $i++) {
                $m = Medir $id $q
                [void]$crudo.Add([PSCustomObject]@{ id = $v.id; grupo = $v.grupo; variante = $v.nombre; consulta = $q.BaseName; rep = $i; ms = $m.ms; paginas = $m.paginas; miss = $m.miss; resultado = $m.resultado; codigo = $m.codigo })
                if ($q.BaseName -eq "P01_explicitas") { $fila.explicitas = $m.resultado }; if ($q.BaseName -eq "P02_total") { $fila.total = $m.resultado }
            }
        }
        Escribir (Join-Path $out "crudo\opciones.csv") $crudo
        if ($cambio["queryTimeout"]) {
            $r = Pedir "$base/repositories/$id" "application/sparql-query; charset=UTF-8" (Join-Path $out "consultas\pesada.rq") "text/csv" 120
            $fila.nota = "consulta que no termina: HTTP " + $r.codigo + " a los " + [math]::Round($r.ms) + " ms"
        }
        $ti = @(); $td = @()
        for ($i = 0; $i -lt 5; $i++) {
            $a = Pedir "$base/repositories/$id/statements" "application/sparql-update" $ins "*/*"; $b = Pedir "$base/repositories/$id/statements" "application/sparql-update" $drop "*/*"
            if ($a.codigo -like "2*") { $ti += $a.ms }; if ($b.codigo -like "2*") { $td += $b.ms }
        }
        $fila.insertar_ms = Mediana $ti; $fila.borrar_ms = Mediana $td
        $s = Tamano $id; if ($s) { $fila.explicitas_wb = $s.explicit; $fila.deducidas_wb = $s.inferred; $fila.total_wb = $s.total }
        Asentar $id
        $fila.disco_mb = Disco $id
        Escribir (Join-Path $out "opciones_repos.csv") ([PSCustomObject]$fila)
        if (-not $conservar) { Borrar $id }
    }
    FinFase
}

if ($listaFases -contains "caliente") {
    Fase "caliente"; Apartar "crudo\caliente.csv"
    $t = Tareas; Write-Output ("   {0} vueltas de calentamiento + {1} rondas de {2} mediciones" -f $rep.calentamiento, $rep.caliente, $t.Count)
    Rondas "caliente" $t ([int]$rep.calentamiento) ([int]$rep.caliente) (Join-Path $out "crudo\caliente.csv")
    FinFase
}

if ($listaFases -contains "cache") {
    Fase "cache"; Apartar "crudo\cache.csv"
    $mb = [int]$cfg.graphdb.cache_pequena_mb
    Write-Output "   reiniciando GraphDB con cache de paginas de $mb MB"
    Apagar; Prender $mb
    foreach ($v in $vEst) { Listo (IdEst $v) | Out-Null }
    $log = Get-ChildItem (Join-Path $homeG "logs") -Filter "main*.log" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1
    if ($log) { $l = Select-String -Path $log.FullName -Pattern "Configured global page cache size" | Select-Object -Last 1; if ($l) { Write-Output ("   GraphDB: " + ($l.Line -replace ".*\] ", "")) } }
    $t = Tareas @("ref", "texto")
    Rondas "cache_${mb}mb" $t ([int]$rep.calentamiento) ([int]$rep.cache) (Join-Path $out "crudo\cache.csv")
    Write-Output "   volviendo a la cache normal"
    Apagar; Prender
    foreach ($v in $vEst) { Listo (IdEst $v) | Out-Null }
    FinFase
}

if ($listaFases -contains "frio") {
    Fase "frio"
    $dq = Join-Path $out "consultas"
    $cT = @(foreach ($n in $cfg.frio.texto) { foreach ($m in "filter", "lucene", "fts") { Get-Item (Join-Path $dq "texto\$($n)_$m.rq") } })
    $cR = @($cfg.frio.referencia | ForEach-Object { Get-Item (Join-Path $dq "complejidad\$_.rq") })
    $vT = $vEst | Where-Object { $_.repo -eq "texto" }; $vR = $vEst | Where-Object { $_.repo -eq "ref" }
    $archF = Join-Path $out "crudo\frio.csv"; $ya = @{}; $r0 = 0
    if (Test-Path $archF) {
        if ($continuar) { foreach ($x in (Import-Csv $archF)) { $ya[$x.repo + "|" + $x.consulta + "|" + $x.metodo]++; $r0 = [math]::Max($r0, [int]$x.ronda) } }
        else { Apartar "crudo\frio.csv" }
    }
    function Faltan($repo, $conds) {
        $l = @(); foreach ($q in $conds) { $i = Info $q; $f = [int]$rep.frio - [int]$ya[$repo + "|" + $i.consulta + "|" + $i.metodo]; for ($j = 0; $j -lt $f; $j++) { $l += $q } }
        return @(Barajar $l)
    }
    $colaT = @(Faltan (IdEst $vT) $cT); $colaR = @(Faltan (IdEst $vR) $cR)
    $n = [math]::Max($colaT.Count, $colaR.Count)
    Write-Output ("   {0} reinicios de GraphDB (unos 20 s cada uno){1}" -f $n, $(if ($r0) { "; ya habia $r0 hechos" } else { "" }))
    for ($k = 0; $k -lt $n; $k++) {
        Apagar; Prender
        $par = @()
        if ($k -lt $colaT.Count) { Listo (IdEst $vT) | Out-Null; $par += [PSCustomObject]@{ repo = (IdEst $vT); variante = $vT.nombre; q = $colaT[$k] } }
        if ($k -lt $colaR.Count) { Listo (IdEst $vR) | Out-Null; $par += [PSCustomObject]@{ repo = (IdEst $vR); variante = $vR.nombre; q = $colaR[$k] } }
        $filas = @(); $o = 0
        foreach ($t in (Barajar $par)) { $o++; $filas += Fila "frio" ($r0 + $k + 1) $o $t (Medir $t.repo $t.q) }
        Escribir (Join-Path $out "crudo\frio.csv") $filas
        Write-Progress -Activity "frio" -Status ("reinicio {0} de {1}" -f ($k + 1), $n) -PercentComplete (($k + 1) * 100 / $n)
    }
    Write-Progress -Activity "frio" -Completed
    FinFase
}

if ($listaFases -contains "rulesets") {
    Fase "rulesets"; Apartar "crudo\rulesets.csv"
    $cola = @(); for ($k = 0; $k -lt [int]$rep.cargas_ruleset; $k++) { $cola += @($cfg.rulesets_carga) }; $cola = Barajar $cola
    $id = $pre + "carga"; $k = 0
    foreach ($r in $cola) {
        $k++; Borrar $id
        try {
            Crear $id @{ ruleset = $r } | Out-Null
            $ms = Cargar $id; $s = Tamano $id
            Escribir (Join-Path $out "crudo\rulesets.csv") ([PSCustomObject]@{ corrida = $k; ruleset = $r; carga_ms = $ms; explicitas_wb = $s.explicit; deducidas_wb = $s.inferred; total_wb = $s.total })
        } catch { Aviso ("ruleset " + $r + ": " + $_.Exception.Message) }
        Borrar $id
        Write-Progress -Activity "rulesets" -Status "$k de $($cola.Count)" -PercentComplete ($k * 100 / $cola.Count)
    }
    Write-Progress -Activity "rulesets" -Completed
    FinFase
}

if ($listaFases -contains "espacio") {
    Fase "espacio"; Apartar "espacio.csv"
    $hay = Repos
    foreach ($v in $vEst) {
        $id = IdEst $v; Write-Output ("   " + $id + " (" + $v.nombre + ")")
        $s = if ($hay -contains $id) { Tamano $id } else { $null }
        $nuevo = $false
        if (-not $s -or [double]$s.total -le 0) {
            Borrar $id; Crear $id (AHash $v.cambio) | Out-Null; Cargar $id | Out-Null; $nuevo = $true
            if ($v.repo -eq "texto") { Pedir "$base/repositories/$id/statements" "application/sparql-update" (Join-Path $out "consultas\conector_lucene.rq") "*/*" 3600 | Out-Null }
        }
        $fe = FilaEspacio $id $v.nombre $null
        Escribir (Join-Path $out "espacio.csv") $fe
        Write-Output ("      {0} MB en disco ({1} MB antes de asentar)" -f $fe.disco_mb, $fe.disco_sin_asentar_mb)
        if ($nuevo -and -not $conservar) { Borrar $id }
    }
    FinFase
}

function MemGraphDB {
    $j = Get-CimInstance Win32_Process -Filter "Name='java.exe'" | Where-Object { $_.CommandLine -like "*$homeG*" } | Select-Object -First 1
    if ($j) { return [math]::Round((Get-Process -Id $j.ProcessId).WorkingSet64 / 1MB) } else { return "" }
}
function Juntar($a, $b) { $h = @{}; foreach ($k in $a.Keys) { $h[$k] = $a[$k] }; if ($b) { foreach ($k in $b.Keys) { $h[$k] = $b[$k] } }; return $h }
if ($listaFases -contains "escala") {
    Fase "escala"
    $esc = $cfg.escala
    $curio = ($esc.fuente -eq "curiocity")
    $dGr = Ruta $esc.carpeta
    $manArch = Join-Path $dGr "manifiesto.json"
    if (-not $curio -and -not (Test-Path $manArch)) { Aviso "no existe $manArch : primero hay que correr preparar_datos_grandes.py (ver LEEME)" }
    else {
        $partes = if ($curio) { @() } else { @(([IO.File]::ReadAllText($manArch, [Text.Encoding]::UTF8) | ConvertFrom-Json).partes) }
        $excl = @($esc.excluir_consultas | Where-Object { $_ })
        $pocas = @($esc.consultas_pocas_veces | Where-Object { $_ })
        if ($esc.heap) { Write-Output ("   reiniciando GraphDB con " + $esc.heap + " de memoria (heap) para la prueba de escala"); $env:GDB_HEAP_SIZE = $esc.heap; Apagar; Prender }
        $script:timeoutQ = [int]$esc.timeout_consulta_s
        $vSel = @(foreach ($r in $esc.variantes) { $vEst | Where-Object { $_.repo -eq $r } })
        $resArch = Join-Path $out "escala_resumen.csv"
        $hechos = if (Test-Path $resArch) { @(Import-Csv $resArch | Where-Object { $_.estado -eq "completo" -and $_.repo -like "*esc_ref" } | ForEach-Object { $_.tamano_m }) } else { @() }
        $varsEscArch = Join-Path $out "escala_variables.json"
        $vEsc = $null
        if (Test-Path $varsEscArch) { $vEsc = AHash ([IO.File]::ReadAllText($varsEscArch, [Text.Encoding]::UTF8) | ConvertFrom-Json); Renderizar (Juntar $vars $vEsc) }
        $dq = Join-Path $out "consultas"
        $parar = $false
        foreach ($tm in $esc.tamanos_millones) {
            if ($parar) { break }
            $etq = "$tm"; $meta = [double]$tm * 1e6
            if ($hechos -contains $etq) { Write-Output "   $tm M ya estaba medido en esta corrida; sigo con el siguiente"; continue }
            if ($curio) {
                $dSz = Join-Path $dGr ([string][int64]$meta)
                if (-not (Test-Path (Join-Path $dSz "*.ttl"))) {
                    Write-Output ("   generando {0} M triples en {1}  ({2})" -f $tm, $dSz, (Get-Date -Format "HH:mm"))
                    $swG = [Diagnostics.Stopwatch]::StartNew()
                    & $py (Join-Path $raizAuto "generador\generar_ttl.py") --perfil (Join-Path $raizAuto "generador\perfil") --datos (Join-Path $dDatos "reales") --triples ([int64]$meta) --salida $dSz | Out-Null
                    if ($LASTEXITCODE -ne 0) { Aviso "el generador fallo con $tm M; se detiene la prueba de escala"; break }
                    Escribir (Join-Path $out "escala_generacion.csv") ([PSCustomObject]@{ tamano_m = $etq; minutos = [math]::Round($swG.Elapsed.TotalMinutes, 1); mb = [math]::Round((Get-ChildItem $dSz -Filter *.ttl | Measure-Object Length -Sum).Sum / 1MB, 1) })
                }
                $lote = @($capas | Where-Object { $_.tipo -eq "ontologia" } | ForEach-Object { [PSCustomObject]@{ archivo = $_.archivo; ruta = $_.ruta; grafo = $_.grafo; triples = 0 } })
                $limMb = if ($esc.partir_desde_mb) { [double]$esc.partir_desde_mb } else { 0 }
                foreach ($fa in (Get-ChildItem $dSz -Filter *.ttl | Sort-Object Name)) {
                    $gr = NombreGrafo $fa.BaseName
                    if ($limMb -gt 0 -and $fa.Length / 1MB -gt $limMb) {
                        $dp = Join-Path $dSz ("partes\" + $fa.BaseName)
                        if (-not (Test-Path (Join-Path $dp "*.ttl"))) {
                            Write-Output ("   partiendo {0} ({1:N0} MB)" -f $fa.Name, ($fa.Length / 1MB))
                            & $py (Join-Path $aqui "partir_ttl.py") $fa.FullName $dp ([int]$esc.lineas_por_parte) | Out-Null
                        }
                        $lote += @(Get-ChildItem $dp -Filter *.ttl | Sort-Object Name | ForEach-Object { [PSCustomObject]@{ archivo = $_.Name; ruta = $_.FullName; grafo = $gr; triples = 0 } })
                    } else {
                        $lote += [PSCustomObject]@{ archivo = $fa.Name; ruta = $fa.FullName; grafo = $gr; triples = 0 }
                    }
                }
                $k = $lote.Count; $acum = $meta
            } else {
                $k = 0; $acum = 0.0
                while ($k -lt $partes.Count -and $acum -lt $meta) { $acum += [double]$partes[$k].triples; $k++ }
                if ($acum -lt $meta * 0.98) { Aviso ("el dataset tiene {0:N1} M triples; este tamano se mide con todo" -f ($acum / 1e6)) }
                $lote = @(for ($i = 0; $i -lt $k; $i++) { [PSCustomObject]@{ archivo = $partes[$i].archivo; ruta = (Join-Path $dGr $partes[$i].archivo); grafo = $esc.grafo; triples = [double]$partes[$i].triples } })
            }
            $activos = if ([double]$tm -le [double]$esc.todas_las_variantes_hasta_millones) { $vSel } else { @($vSel | Where-Object { $_.repo -eq "ref" }) }
            Paso ("   --- {0} M: {1} archivos, {2:N0} triples {3}, {4} repositorio(s)  ({5})" -f $tm, $k, $acum, $(if ($curio) { "de CURIOCITY" } else { "de WatDiv" }), $activos.Count, (Get-Date -Format "HH:mm"))
            Estado ("escala_" + $etq + "M_inicio")
            $resumen = @()
            foreach ($v in $activos) {
                $id = $pre + "esc_" + $v.repo
                $fr = [PSCustomObject][ordered]@{ tamano_m = $etq; triples_dataset = $acum; partes = $k; variante = $v.nombre; repo = $id; estado = "completo"
                    carga_min = ""; carga_partes_s = ""; triples_por_s = ""; conector_lucene_ms = ""; explicitas_wb = ""; deducidas_wb = ""; total_wb = ""
                    disco_mb = ""; graphdb_mb_carga = ""; graphdb_mb_consultas = ""; arranque_s = ""; nota = "" }
                Borrar $id
                $sw = [Diagnostics.Stopwatch]::StartNew(); $msP = 0.0; $acP = 0.0
                try {
                    $cam = AHash $v.cambio; $cam["queryTimeout"] = [string]$esc.timeout_consulta_s
                    Crear $id $cam | Out-Null
                    if (-not $curio -and $esc.incluir_curiocity) { Cargar $id | Out-Null }
                    for ($i = 0; $i -lt $k; $i++) {
                        $p = $lote[$i]
                        $ms = CargarArchivo $id $p.ruta $p.grafo; $msP += $ms; $acP += [double]$p.triples
                        Escribir (Join-Path $out "crudo\escala_carga.csv") ([PSCustomObject]@{ tamano_m = $etq; variante = $v.nombre; parte = $i + 1; archivo = $p.archivo; triples = $p.triples; ms = $ms
                            acumulado_triples = $acP; acumulado_min = [math]::Round($sw.Elapsed.TotalMinutes, 2) })
                        Write-Progress -Activity ("carga de " + $id + " (" + $tm + " M)") -Status ("parte {0} de {1}" -f ($i + 1), $k) -PercentComplete (($i + 1) * 100 / $k)
                        if ($sw.Elapsed.TotalMinutes -gt [double]$esc.limite_minutos_carga) { throw ("la carga supero el limite de " + $esc.limite_minutos_carga + " minutos") }
                    }
                    Write-Progress -Activity "carga" -Completed
                    if ($v.repo -eq "texto") { $fr.conector_lucene_ms = (Pedir "$base/repositories/$id/statements" "application/sparql-update" (Join-Path $dq "conector_lucene.rq") "*/*" 7200).ms }
                } catch {
                    $fr.estado = "fallo"; $fr.nota = $_.Exception.Message; Aviso ($id + ": " + $fr.nota)
                    if ($v.repo -eq "ref") { $parar = $true }
                }
                $sw.Stop()
                $fr.carga_min = [math]::Round($sw.Elapsed.TotalMinutes, 2)
                $fr.carga_partes_s = [math]::Round($msP / 1000, 1)
                if ($msP -gt 0) { $fr.triples_por_s = [math]::Round($acum / ($msP / 1000)) }
                $s = Tamano $id; if ($s) { $fr.explicitas_wb = $s.explicit; $fr.deducidas_wb = $s.inferred; $fr.total_wb = $s.total }
                if ($curio -and $s -and $msP -gt 0) { $fr.triples_por_s = [math]::Round([double]$s.explicit / ($msP / 1000)) }
                $fr.graphdb_mb_carga = MemGraphDB
                if ($fr.estado -eq "completo") {
                    $fe = FilaEspacio $id $v.nombre ([ordered]@{ tamano_m = $etq })
                    Escribir (Join-Path $out "espacio.csv") $fe; $fr.disco_mb = $fe.disco_mb
                } else { $fr.disco_mb = Disco $id }
                Write-Output ("      {0,-22} {1} en {2} min ({3:N0} triples/s), {4} MB en disco" -f $id, $fr.estado, $fr.carga_min, $fr.triples_por_s, $fr.disco_mb)
                $resumen += $fr
            }
            $ok = @($resumen | Where-Object { $_.estado -eq "completo" })
            if ($ok.Count) {
                if ($curio -and -not $vars["PIEZA"]) {
                    $idr = @($ok | Where-Object { $_.repo -eq ($pre + "esc_ref") })[0].repo; if (-not $idr) { $idr = $ok[0].repo }
                    $pz = @(Sparql $idr "SELECT ?g (COUNT(DISTINCT ?p) AS ?n) WHERE { GRAPH ?g { ?p a $E22 } } GROUP BY ?g ORDER BY DESC(?n)")
                    $vars["GRAFO"] = if ($pz.Count) { $pz[0].g } else { $lote[-1].grafo }
                    $pi = @(Sparql $idr "SELECT ?p WHERE { GRAPH <$($vars['GRAFO'])> { ?p a $E22 } } ORDER BY ?p LIMIT 1")
                    $vars["PIEZA"] = if ($pi.Count) { "<" + $pi[0].p + ">" } else { "<urn:sin:pieza>" }
                    [IO.File]::WriteAllText($varsArch, ($vars | ConvertTo-Json), $utf)
                    Renderizar $vars
                    Write-Output ("      grafo de prueba: " + $vars["GRAFO"] + "   pieza de prueba: " + $vars["PIEZA"])
                }
                if ($curio) { $vEsc = @{} }
                if (-not $vEsc) {
                    $idr = @($ok | Where-Object { $_.repo -eq ($pre + "esc_ref") })[0].repo; if (-not $idr) { $idr = $ok[0].repo }
                    $vEsc = @{}
                    foreach ($c in $esc.constantes.PSObject.Properties) {
                        $r = @(Sparql $idr $c.Value)
                        $vEsc[$c.Name] = if ($r.Count -and $r[0].x) { "<" + $r[0].x + ">" } else { Aviso ("no encontre valor para " + $c.Name); "<urn:sin:valor>" }
                    }
                    $tx = @(Sparql $idr "SELECT ?t WHERE { ?r <http://purl.org/stuff/rev#text> ?t } LIMIT 50")
                    $pal = ($tx | ForEach-Object { $_.t -split '[^\p{L}]+' } | Where-Object { $_.Length -ge 6 } | Group-Object | Sort-Object Count -Descending | Select-Object -First 1).Name
                    $vEsc["PALABRA"] = if ($pal) { $pal.ToLower() } else { "the" }
                    [IO.File]::WriteAllText($varsEscArch, ($vEsc | ConvertTo-Json), $utf)
                    Renderizar (Juntar $vars $vEsc)
                    Write-Output ("      constantes: " + (($vEsc.GetEnumerator() | Sort-Object Key | ForEach-Object { $_.Key + "=" + ($_.Value -replace '.*[/#]', '' -replace '>', '') }) -join ", "))
                }
                $pool = @(Get-ChildItem (Join-Path $dq "complejidad") -Filter *.rq | Sort-Object Name | Where-Object { $excl -notcontains $_.BaseName })
                $nd = @($vEst | ForEach-Object { $_.dirigidas } | Where-Object { $_ } | Sort-Object -Unique)
                $dir = @($nd | ForEach-Object { Get-Item (Join-Path $dq "opciones\$_.rq") })
                $tex = @(Get-ChildItem (Join-Path $dq "texto") -Filter *.rq | Sort-Object Name)
                $tareas = New-Object System.Collections.ArrayList
                if ($curio) {
                    foreach ($fr in $ok) {
                        $rp = $fr.repo.Substring(($pre + "esc_").Length)
                        $qs = if ($rp -eq "texto") { $tex } else { $pool + $dir }
                        foreach ($q in $qs) { [void]$tareas.Add([PSCustomObject]@{ repo = $fr.repo; variante = $fr.variante; q = $q }) }
                    }
                } else {
                    $wq = @(Get-ChildItem (Join-Path $dq "escala") -Filter "W_*.rq" | Sort-Object Name)
                    $wtF = Get-Item (Join-Path $dq "escala\WT_filter.rq"); $wtS = Get-Item (Join-Path $dq "escala\WT_fts.rq")
                    foreach ($fr in $ok) {
                        $rp = $fr.repo.Substring(($pre + "esc_").Length)
                        $qs = if ($rp -eq "texto") { $tex + $wq + @($wtF, $wtS) } else { $pool + $dir + $wq + @($wtF) }
                        foreach ($q in $qs) { [void]$tareas.Add([PSCustomObject]@{ repo = $fr.repo; variante = $fr.variante; q = $q }) }
                    }
                }
                Write-Output ("      caliente: {0} + {1} rondas de {2} consultas" -f $esc.calentamiento, $esc.reps, $tareas.Count)
                for ($i = 0; $i -lt [int]$esc.calentamiento; $i++) { foreach ($t in $tareas) { Medir $t.repo $t.q | Out-Null } }
                $idR0 = $pre + "esc_ref"
                if ($pocas.Count -and @($ok | Where-Object { $_.repo -eq $idR0 }).Count) {
                    $vR0 = ($vEst | Where-Object { $_.repo -eq "ref" }).nombre
                    foreach ($n in $pocas) {
                        $qp = Get-Item (Join-Path $dq "complejidad\$n.rq") -ErrorAction SilentlyContinue; if (-not $qp) { continue }
                        $filas = @()
                        for ($j = 1; $j -le [int]$esc.pocas_veces_reps; $j++) { $f = Fila "escala_pocas" $j 1 ([PSCustomObject]@{ repo = $idR0; variante = $vR0; q = $qp }) (Medir $idR0 $qp); $f | Add-Member tamano_m $etq; $filas += $f }
                        Escribir (Join-Path $out "crudo\escala_caliente.csv") $filas
                        Write-Output ("      {0}: {1} ms (mediana de {2})" -f $n, (Mediana ($filas | ForEach-Object { [double]$_.ms })), $filas.Count)
                    }
                }
                for ($r = 1; $r -le [int]$esc.reps; $r++) {
                    $filas = New-Object System.Collections.ArrayList; $o = 0
                    foreach ($t in (Barajar $tareas)) { $o++; $f = Fila "escala" $r $o $t (Medir $t.repo $t.q); $f | Add-Member tamano_m $etq; [void]$filas.Add($f) }
                    Escribir (Join-Path $out "crudo\escala_caliente.csv") $filas
                    Write-Progress -Activity ("escala " + $tm + " M") -Status "ronda $r de $($esc.reps)" -PercentComplete ($r * 100 / [int]$esc.reps)
                }
                Write-Progress -Activity "escala" -Completed
                $memQ = MemGraphDB; foreach ($fr in $ok) { $fr.graphdb_mb_consultas = $memQ }
                $idR = $pre + "esc_ref"; $idT = $pre + "esc_texto"
                $cR = @(foreach ($n in $esc.frio_referencia) { Get-ChildItem $dq -Recurse -Filter "$n.rq" | Where-Object { $_.DirectoryName -notlike "*opciones*" } | Select-Object -First 1 })
                $cT = @(foreach ($n in $esc.frio_texto) { Get-Item (Join-Path $dq "texto\$n.rq") })
                $hayT = @($ok | Where-Object { $_.repo -eq $idT }).Count -gt 0; $hayR = @($ok | Where-Object { $_.repo -eq $idR }).Count -gt 0
                $colaR = @(); $colaT = @()
                for ($j = 0; $j -lt [int]$esc.frio_reps; $j++) { if ($hayR) { $colaR += Barajar $cR }; if ($hayT) { $colaT += Barajar $cT } }
                $nF = [math]::Max($colaR.Count, $colaT.Count)
                Write-Output ("      frio: {0} reinicios de GraphDB" -f $nF)
                for ($j = 0; $j -lt $nF; $j++) {
                    Apagar
                    $sw = [Diagnostics.Stopwatch]::StartNew(); Prender; $msG = $sw.ElapsedMilliseconds
                    $par = @()
                    if ($j -lt $colaR.Count) { $par += [PSCustomObject]@{ repo = $idR; variante = ($vEst | Where-Object { $_.repo -eq "ref" }).nombre; q = $colaR[$j] } }
                    if ($j -lt $colaT.Count) { $par += [PSCustomObject]@{ repo = $idT; variante = ($vEst | Where-Object { $_.repo -eq "texto" }).nombre; q = $colaT[$j] } }
                    foreach ($t in $par) {
                        $sw2 = [Diagnostics.Stopwatch]::StartNew(); Listo $t.repo | Out-Null
                        Escribir (Join-Path $out "crudo\escala_arranque.csv") ([PSCustomObject]@{ tamano_m = $etq; reinicio = $j + 1; graphdb_ms = $msG; repo = $t.repo; repo_listo_ms = $sw2.ElapsedMilliseconds })
                    }
                    $filas = @(); $o = 0
                    foreach ($t in (Barajar $par)) { $o++; $f = Fila "escala_frio" ($j + 1) $o $t (Medir $t.repo $t.q); $f | Add-Member tamano_m $etq; $filas += $f }
                    Escribir (Join-Path $out "crudo\escala_frio.csv") $filas
                }
                $arr = @(Import-Csv (Join-Path $out "crudo\escala_arranque.csv") -ErrorAction SilentlyContinue | Where-Object { $_.tamano_m -eq $etq })
                foreach ($fr in $ok) { $a2 = @($arr | Where-Object { $_.repo -eq $fr.repo }); if ($a2.Count) { $fr.arranque_s = [math]::Round(((Mediana ($a2 | ForEach-Object { [double]$_.graphdb_ms })) + (Mediana ($a2 | ForEach-Object { [double]$_.repo_listo_ms }))) / 1000, 1) } }
            }
            Escribir $resArch $resumen
            Estado ("escala_" + $etq + "M_fin")
            if (-not $conservar) { foreach ($fr in $resumen) { Borrar $fr.repo } }
            Write-Output "      actualizando el Excel con lo medido hasta ahora..."
            & $py (Join-Path $aqui "analizar_excel.py") $out | Out-Null
        }
        $script:timeoutQ = if ($cfg.timeout_consulta_s) { [int]$cfg.timeout_consulta_s } else { 120 }
        if ($esc.heap) { Write-Output "   GraphDB vuelve a su memoria normal"; Remove-Item Env:GDB_HEAP_SIZE -ErrorAction SilentlyContinue; Apagar; Prender }
    }
    FinFase
}

if ($listaFases -contains "limpiar" -and -not $conservar) {
    Paso "`n== limpiar"
    foreach ($r in (Repos)) { if ($r -like "$pre*") { Borrar $r; Write-Output "   borrado $r" } }
}

if ($listaFases -contains "excel") {
    Paso "`n== excel"
    Estado "fin"
    & $py (Join-Path $aqui "analizar_excel.py") $out
}
if ($listaFases -contains "comparar") {
    Paso "`n== comparar cargas"
    & $py (Join-Path $aqui "analisis_paper.py")
}
Paso ("`nlisto. resultados en " + $out)
