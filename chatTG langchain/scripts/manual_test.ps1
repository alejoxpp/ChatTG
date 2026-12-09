<#
.SYNOPSIS
    Prueba manual end-to-end del panel admin de ChatTG (CRUD por recurso).

.DESCRIPTION
    Ejecuta un flujo crear -> listar -> actualizar -> eliminar contra la API
    para calendario, sedes, canales, avisos, tarifas, chunks y pico y placa.
    Los borrados son soft delete (desactivan) salvo calendario, que borra la fila.

.PARAMETER BaseUrl
    URL base de la API. Por defecto http://localhost:8000/api/v1

.PARAMETER AdminKey
    API key enviada en el header X-Admin-Key.

.PARAMETER KeepData
    Si se indica, no elimina/desactiva los registros de prueba al final.

.EXAMPLE
    .\scripts\manual_test.ps1

.EXAMPLE
    .\scripts\manual_test.ps1 -BaseUrl http://localhost:8000/api/v1 -KeepData
#>
[CmdletBinding()]
param(
    [string]$BaseUrl = "http://localhost:8000/api/v1",
    [string]$AdminKey = "gn-transito-giron-2026",
    [switch]$KeepData
)

$ErrorActionPreference = "Stop"

$script:BaseUrl = $BaseUrl.TrimEnd("/")
$script:Headers = @{ "X-Admin-Key" = $AdminKey }
$script:KeepData = [bool]$KeepData
$script:Marker = Get-Date -Format "yyyyMMddHHmmss"

function Write-Step {
    param([string]$Message)
    Write-Host ""
    Write-Host "== $Message ==" -ForegroundColor Cyan
}

function Write-Ok {
    param([string]$Message)
    Write-Host "  [OK]   $Message" -ForegroundColor Green
}

function Write-Info {
    param([string]$Message)
    Write-Host "         $Message" -ForegroundColor Gray
}

function Invoke-Api {
    param(
        [Parameter(Mandatory = $true)][string]$Method,
        [Parameter(Mandatory = $true)][string]$Path,
        $Body
    )
    $request = @{
        Method  = $Method
        Uri     = "$script:BaseUrl$Path"
        Headers = $script:Headers
    }
    if ($PSBoundParameters.ContainsKey("Body") -and $null -ne $Body) {
        $request.ContentType = "application/json"
        $request.Body = ($Body | ConvertTo-Json -Depth 10 -Compress)
    }
    return Invoke-RestMethod @request
}

function Invoke-Flow {
    param([string]$Name, [scriptblock]$Action)
    Write-Step $Name
    try {
        & $Action
        Write-Ok "$Name completado"
    }
    catch {
        Write-Host "  [FAIL] $Name : $($_.Exception.Message)" -ForegroundColor Red
        if ($_.ErrorDetails -and $_.ErrorDetails.Message) {
            Write-Host "         $($_.ErrorDetails.Message)" -ForegroundColor DarkRed
        }
    }
}

Write-Host "ChatTG - Prueba manual del panel admin" -ForegroundColor White
Write-Info "BaseUrl : $script:BaseUrl"
Write-Info "Marker  : $script:Marker"
if ($script:KeepData) {
    Write-Info "KeepData activo: no se eliminaran registros de prueba"
}

# -- Preflight ---------------------------------------------------------------

Invoke-Flow "Preflight: health" {
    $health = Invoke-Api GET "/admin/health"
    Write-Info ($health | ConvertTo-Json -Compress)
}

Invoke-Flow "Preflight: auth/verify" {
    $auth = Invoke-Api GET "/admin/auth/verify"
    Write-Info ($auth | ConvertTo-Json -Depth 5 -Compress)
}

# -- Calendario (borrado fisico) ---------------------------------------------

Invoke-Flow "Calendario: crear/listar/actualizar/eliminar" {
    $created = Invoke-Api POST "/admin/calendar" @{
        tipo                = "cierre_parcial"
        fecha_inicio        = "2027-01-10T08:00:00"
        fecha_fin           = "2027-01-10T12:00:00"
        servicios_afectados = "traspaso,matricula"
        mensaje_publico     = "Prueba manual $script:Marker"
        prioridad           = 1
    }
    Write-Info "creado id=$($created.id) tipo=$($created.tipo)"

    $list = Invoke-Api GET "/admin/calendar?limit=10"
    Write-Info "lista total=$($list.total)"

    $updated = Invoke-Api PUT "/admin/calendar/$($created.id)" @{
        mensaje_publico = "Actualizado $script:Marker"
    }
    Write-Info "mensaje_publico='$($updated.mensaje_publico)'"

    if (-not $script:KeepData) {
        Invoke-Api DELETE "/admin/calendar/$($created.id)" | Out-Null
        Write-Info "eliminado id=$($created.id)"
    }
}

# -- Sedes -------------------------------------------------------------------

Invoke-Flow "Sedes: crear/listar/actualizar/eliminar" {
    $created = Invoke-Api POST "/admin/sedes" @{
        nombre         = "Sede Prueba $script:Marker"
        direccion      = "Calle Prueba 123"
        telefonos      = @("+57 3001112233", "+57 3001112244")
        correos        = @("prueba1@example.com", "prueba2@example.com")
        portal_web     = "https://example.com"
        activo         = $true
        vigencia_desde = "2027-01-01T00:00:00"
    }
    Write-Info "creada id=$($created.id)"

    $list = Invoke-Api GET "/admin/sedes"
    Write-Info "lista total=$($list.total)"

    $updated = Invoke-Api PUT "/admin/sedes/$($created.id)" @{
        telefonos = @("+57 3009998877", "+57 3009998888")
    }
    Write-Info "telefonos=$($updated.telefonos -join ', ')"

    if (-not $script:KeepData) {
        Invoke-Api DELETE "/admin/sedes/$($created.id)" | Out-Null
        Write-Info "desactivada id=$($created.id)"
    }
}

# -- Canales -----------------------------------------------------------------

Invoke-Flow "Canales: crear/listar/actualizar/eliminar" {
    $created = Invoke-Api POST "/admin/canales" @{
        tipo           = "whatsapp"
        valor          = "+57 3005556677"
        activo         = $true
        vigencia_desde = "2027-01-01T00:00:00"
    }
    Write-Info "creado id=$($created.id) tipo=$($created.tipo)"

    $list = Invoke-Api GET "/admin/canales"
    Write-Info "lista total=$($list.total)"

    $updated = Invoke-Api PUT "/admin/canales/$($created.id)" @{
        valor = "+57 3005556688"
    }
    Write-Info "valor='$($updated.valor)'"

    if (-not $script:KeepData) {
        Invoke-Api DELETE "/admin/canales/$($created.id)" | Out-Null
        Write-Info "desactivado id=$($created.id)"
    }
}

# -- Avisos ------------------------------------------------------------------

Invoke-Flow "Avisos: crear/listar/actualizar/eliminar" {
    $created = Invoke-Api POST "/admin/avisos" @{
        titulo       = "Aviso prueba $script:Marker"
        contenido    = "Contenido inicial de prueba"
        tipo         = "informativo"
        fecha_inicio = "2027-01-01T00:00:00"
        fecha_fin    = "2027-01-31T23:59:59"
        canales      = @("web", "whatsapp")
        activo       = $true
    }
    Write-Info "creado id=$($created.id)"

    $list = Invoke-Api GET "/admin/avisos"
    Write-Info "lista total=$($list.total)"

    $updated = Invoke-Api PUT "/admin/avisos/$($created.id)" @{
        contenido = "Contenido actualizado $script:Marker"
        activo    = $false
    }
    Write-Info "contenido='$($updated.contenido)' activo=$($updated.activo)"

    if (-not $script:KeepData) {
        Invoke-Api DELETE "/admin/avisos/$($created.id)" | Out-Null
        Write-Info "desactivado id=$($created.id)"
    }
}

# -- Tarifas (versionadas: sin update) ---------------------------------------

Invoke-Flow "Tarifas: crear/listar/eliminar (sin update)" {
    $created = Invoke-Api POST "/admin/tariffs" @{
        vigencia      = 2099
        tipo_vehiculo = "AUTO"
        tramite       = "manual_$script:Marker"
        concepto      = "Prueba manual"
        valor         = 12345
        moneda        = "COP"
    }
    Write-Info "creada id=$($created.id)"

    $list = Invoke-Api GET "/admin/tariffs?tramite=manual_$script:Marker"
    Write-Info "lista total=$($list.total)"

    if (-not $script:KeepData) {
        Invoke-Api DELETE "/admin/tariffs/$($created.id)" | Out-Null
        Write-Info "marcada borrada id=$($created.id)"
    }
}

# -- Chunks ------------------------------------------------------------------

Invoke-Flow "Chunks: crear/listar/actualizar/archivar" {
    $docId = "manual-test-$script:Marker"
    $created = Invoke-Api POST "/admin/chunks" @{
        documento_id = $docId
        indice       = 0
        contenido    = "Texto de prueba $script:Marker"
        tipo         = "texto_legal"
    }
    Write-Info "creado id=$($created.id) doc=$docId"

    $list = Invoke-Api GET "/admin/chunks/$docId"
    Write-Info "lista total=$($list.total)"

    $updated = Invoke-Api PUT "/admin/chunks/$($created.id)" @{
        contenido = "Texto actualizado $script:Marker"
    }
    Write-Info "contenido='$($updated.contenido)' version=$($updated.version)"

    if (-not $script:KeepData) {
        Invoke-Api DELETE "/admin/chunks/$($created.id)" | Out-Null
        Write-Info "archivado id=$($created.id)"
    }
}

# -- Pico y placa ------------------------------------------------------------

Invoke-Flow "Pico y placa: crear/listar/vigente/actualizar/eliminar" {
    $created = Invoke-Api POST "/admin/pico-placa" @{
        fecha          = "2027-02-15T00:00:00"
        digitos        = "1,2"
        tipo_vehiculo  = "AUTO"
        horario_inicio = "06:00"
        horario_fin    = "20:00"
        regla_oficial  = "Resolucion de prueba $script:Marker"
    }
    Write-Info "creada id=$($created.id)"

    $list = Invoke-Api GET "/admin/pico-placa?fecha=2027-02-15"
    Write-Info "lista total=$($list.total)"

    $vig = Invoke-Api GET "/admin/pico-placa/vigente?fecha=2027-02-15&tipo_vehiculo=AUTO"
    Write-Info "vigente digitos=$($vig.digitos) horario=$($vig.horario_inicio)-$($vig.horario_fin)"

    $updated = Invoke-Api PUT "/admin/pico-placa/$($created.id)" @{
        horario_fin = "19:00"
    }
    Write-Info "horario_fin='$($updated.horario_fin)'"

    if (-not $script:KeepData) {
        Invoke-Api DELETE "/admin/pico-placa/$($created.id)" | Out-Null
        Write-Info "desactivada id=$($created.id)"
    }
}

Write-Host ""
Write-Host "Prueba manual finalizada." -ForegroundColor White
Write-Info "Los DELETE son soft delete (activo=false / estado=archivado / es_borrado=true),"
Write-Info "excepto calendario, que elimina la fila. Usa -KeepData para conservar los datos."
