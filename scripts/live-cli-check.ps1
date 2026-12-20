[CmdletBinding()]
param(
    [ValidateSet("smoke", "full")][string]$Suite = "smoke",
    [string[]]$Modes = @(),
    [Parameter(Mandatory = $true)]
    [string]$Target,

    [Parameter(Mandatory = $true)]
    [string]$Connection,

    [Parameter(Mandatory = $true)]
    [string]$Resource,

    [string]$Backend = "system",

    [switch]$PlanOnly,

    [string]$Python = ".\.venv\Scripts\python.exe",

    [switch]$DebugArtifacts,
    [string]$OutputRoot = ".tmp_tests\cli_live"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$repoRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
. (Join-Path $PSScriptRoot "_validation_helpers.ps1")
. (Join-Path $PSScriptRoot "_artifact_privacy.ps1")

function Add-LiveCase {
    param(
        [Parameter(Mandatory = $true)]
        [AllowEmptyCollection()]
        [System.Collections.ArrayList]$Cases,
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][ValidateSet("PASS", "FAIL", "N/A")][string]$Status,
        [AllowEmptyCollection()][string[]]$FailureReasons = @(),
        $Process = $null,
        [System.Collections.IDictionary]$Evidence = @{}
    )

    $case = [ordered]@{
        name = $Name
        status = $Status
        failure_reasons = @($FailureReasons)
    }
    if ($null -ne $Process) {
        $case.process = $Process
    }
    foreach ($key in $Evidence.Keys) { $case[$key] = $Evidence[$key] }
    [void]$Cases.Add([pscustomobject]$case)
    Write-CaseStatus `
        -Status $Status `
        -Context "[live][cli]" `
        -Name $Name `
        -FailureReasons $FailureReasons
}

function Get-SummaryCounts {
    param(
        [Parameter(Mandatory = $true)]
        [AllowEmptyCollection()]
        [System.Collections.ArrayList]$Cases
    )

    return [ordered]@{
        passed = @($Cases | Where-Object { $_.status -eq "PASS" }).Count
        failed = @($Cases | Where-Object { $_.status -eq "FAIL" }).Count
        not_applicable = @($Cases | Where-Object { $_.status -eq "N/A" }).Count
        total = $Cases.Count
    }
}

function Test-CloseNumber {
    param(
        [Parameter(Mandatory = $true)][double]$Actual,
        [Parameter(Mandatory = $true)][double]$Expected,
        [double]$AbsoluteTolerance = 0.000001,
        [double]$RelativeTolerance = 0.000001
    )

    $limit = [math]::Max($AbsoluteTolerance, [math]::Abs($Expected) * $RelativeTolerance)
    return [math]::Abs($Actual - $Expected) -le $limit
}

function Get-PlannedLiveCases {
    param([Parameter(Mandatory = $true)][int[]]$Channels)

    if ($Suite -eq 'full') {
        return @('identity', 'baseline-error-drain', 'sync/initial-safe-off') +
            @($Channels | ForEach-Object { "ch$_/initial-safe-off" }) + @($fullInventory.name) +
            @('sync/final-safe-off') +
            @($Channels | ForEach-Object { "ch$_/final-safe-off" }) +
            @('final-error-queue')
    }
    $planned = [System.Collections.ArrayList]::new()
    [void]$planned.Add("identity")
    [void]$planned.Add("baseline-error-drain")
    foreach ($channel in $Channels) {
        [void]$planned.Add("ch${channel}/output-off-before")
        [void]$planned.Add("ch${channel}/sine-config")
        [void]$planned.Add("ch${channel}/sine-readback")
        [void]$planned.Add("ch${channel}/output-off-after")
    }
    [void]$planned.Add("final-error-queue")
    return @($planned)
}

function Write-CompletionSummary {
    param(
        [Parameter(Mandatory = $true)]
        [ValidateSet("PLANNED", "PASS", "FAIL", "CANCELLED")]
        [string]$Result,
        [Parameter(Mandatory = $true)]$Run,
        [bool]$ShareableAvailable = $true
    )

    Write-Host ""
    Write-Host "Result: $Result"
    Write-Host ""
    if ($DebugArtifacts -or -not $ShareableAvailable) {
        Write-Host "Private artifacts:"
        Write-Host "  $($Run.Private)"
        Write-Host ""
    }
    Write-Host "Shareable report:"
    Write-Host $(if ($ShareableAvailable) { "  $(Join-Path $Run.Shareable 'report.json')" } else { "  unavailable" })
    Write-Host "Shareable summary:"
    Write-Host $(if ($ShareableAvailable) { "  $(Join-Path $Run.Shareable 'summary.md')" } else { "  unavailable" })
}

function Get-ValidationSummary {
    param(
        [Parameter(Mandatory = $true)]$Report
    )

    $lines = @(
        "# Live CLI Validation Summary",
        "",
        "- Result: $($Report.status)",
        "- Suite: $($Report.suite)",
        "- Selected modes: $($Report.selected_modes -join ', ')",
        "- Applicable modes: $($Report.applicable_modes -join ', ')",
        "- Validation mode: $($Report.validation_mode)",
        "- Expected model: $($Report.expected_model)",
        "- Git commit: $($Report.git_head)",
        "- Connection: $($Report.connection)",
        "- Backend: $($Report.backend)",
        "- Resource: $($Report.resource)",
        "- Hardware touched: $($Report.hardware_touched.ToString().ToLowerInvariant())",
        "- VISA I/O performed: $($Report.visa_io_performed.ToString().ToLowerInvariant())"
    )
    if ('sync_reset_safety' -in $Report.PSObject.Properties.Name) {
        $lines += "- Sync reset warning: $($Report.sync_reset_safety.warning)"
        $lines += "- Safe Sync wiring confirmed by operator: $($Report.sync_reset_safety.wiring_confirmed)"
    }
    $lines += @("", "## Cases", "")
    foreach ($case in @($Report.cases)) {
        $lines += "- $($case.status): $($case.name)"
        if ('verification_method' -in $case.PSObject.Properties.Name) {
            $lines += "  - Method: $($case.verification_method). Cleanup: $($case.cleanup_status)."
            if ('sync_reset_off' -in $case.PSObject.Properties.Name -and $case.sync_reset_off) {
                $sync = $case.sync_reset_off
                $lines += "  - Sync OFF before reset: $($sync.before_reset). After reset: $($sync.after_reset). Reset failure cleanup: $($sync.failure_cleanup)."
            }
            if ('sync_cleanup_status' -in $case.PSObject.Properties.Name -and $case.sync_cleanup_status) {
                $lines += "  - Case Sync OFF cleanup: $($case.sync_cleanup_status)."
            }
            if ($case.evidence_level) { $lines += "  - Evidence: $($case.evidence_level)." }
            if ($case.manual_observation) {
                $lines += "  - Expected: $($case.manual_observation.expected)"
                $lines += "  - Operator response: $($case.manual_observation.response)"
            }
        }
        foreach ($reason in @($case.failure_reasons)) {
            $lines += "  - $reason"
        }
    }
    return ($lines -join "`n") + "`n"
}

function Get-PreflightFailureReasons {
    # Read only the shareable report this run's Preflight just published:
    # its failure reasons are already privacy-filtered, unlike raw stdout.
    # Artifacts keep the established layout
    # (_preflight/run_*/shareable/report.json). Ownership is proven two
    # ways, neither of which enumerates the shared _preflight root (it
    # may be traversable and creatable under but not enumerable):
    # Preflight writes its run directory name to a pointer file inside
    # this run's private directory, and that name must carry the unique
    # suffix this run supplied. The report is then probed by exact path,
    # so historical or parallel runs sharing _preflight are never cited
    # and no directory snapshot guessing is involved. Anything unexpected
    # returns no reasons and the caller keeps the exit-code message.
    param(
        [Parameter(Mandatory = $true)][string]$PreflightRoot,
        [Parameter(Mandatory = $true)][AllowEmptyString()][string]$RunSuffix,
        [Parameter(Mandatory = $true)][string]$RunPointerPath,
        [Parameter(Mandatory = $true)][string]$ExpectedModel,
        [string]$Resource = ''
    )
    try {
        # \A/\z, not ^/$: $ also matches before a trailing newline.
        if ($RunSuffix -notmatch '\A[A-Za-z0-9]+\z') { return @() }
        if (-not (Test-Path -LiteralPath $RunPointerPath -PathType Leaf)) { return @() }
        $runName = [IO.File]::ReadAllText($RunPointerPath).TrimEnd("`r", "`n")
        if ($runName -notmatch ('\Arun_[A-Za-z0-9_]+_' + [regex]::Escape($RunSuffix) + '\z')) {
            return @()
        }
        $reportPath = Join-Path (Join-Path $PreflightRoot $runName) 'shareable/report.json'
        if (-not (Test-Path -LiteralPath $reportPath -PathType Leaf)) { return @() }
        $preflightReport = [IO.File]::ReadAllText($reportPath) | ConvertFrom-Json -ErrorAction Stop
        if ($preflightReport.kind -cne 'cli-preflight' -or
            $preflightReport.status -cne 'FAIL' -or
            $preflightReport.target -cne $ExpectedModel) { return @() }
        $reasons = [System.Collections.Generic.List[string]]::new()
        foreach ($case in @($preflightReport.cases)) {
            if ($case.status -cne 'FAIL') { continue }
            foreach ($reason in @($case.failure_reasons)) {
                $text = ([string]$reason).Trim()
                if ([string]::IsNullOrWhiteSpace($text) -or $text.Length -gt 300 -or
                    $text -match '[\x00-\x1F\x7F]' -or
                    (-not [string]::IsNullOrWhiteSpace($Resource) -and
                        $text.Contains($Resource))) { continue }
                if (-not $reasons.Contains($text)) { $reasons.Add($text) }
                if ($reasons.Count -ge 8) { return @($reasons) }
            }
        }
        return @($reasons)
    } catch {
        return @()
    }
}

function Publish-LiveArtifacts {
    param(
        [Parameter(Mandatory = $true)]$Report,
        [Parameter(Mandatory = $true)]$Run,
        [AllowEmptyCollection()][string[]]$ExtraSensitiveValues = @()
    )

    if ($Report.suite -eq 'full' -and $Report.status -eq 'PASS') {
        try { $null = Assert-FullGitRevision -ProjectRoot $repoRoot -ExpectedHead $Report.git_head } catch {
            $Report.status = 'FAIL'
            $Report.git_clean = $false
            $reportCases = [System.Collections.ArrayList]::new()
            $reportCases.AddRange(@($Report.cases))
            Add-LiveCase -Cases $reportCases -Name 'git-provenance' -Status FAIL -FailureReasons $_.Exception.Message
            $Report.cases = @($reportCases)
            $Report.summary_counts = Get-SummaryCounts -Cases $reportCases
        }
    }
    return (Publish-ValidationArtifacts -Report $Report -Run $Run -RepoRoot $repoRoot `
        -SummaryText (Get-ValidationSummary -Report $Report) -Resource $Resource `
        -SensitiveValues $ExtraSensitiveValues -DebugArtifacts:$DebugArtifacts)
}

function Add-RemainingChannelCases {
    param(
        [Parameter(Mandatory = $true)]
        [AllowEmptyCollection()]
        [System.Collections.ArrayList]$Cases,
        [Parameter(Mandatory = $true)][int[]]$Channels,
        [Parameter(Mandatory = $true)][string]$Reason
    )

    if ($Suite -eq 'full') {
        foreach ($recipe in @($fullInventory)) {
            Add-LiveCase -Cases $Cases -Name $recipe.name -Status 'N/A' -FailureReasons $Reason -Evidence (Get-FullCaseEvidence $recipe)
        }
        return
    }
    foreach ($channel in $Channels) {
        foreach ($suffix in @("output-off-before", "sine-config", "sine-readback", "output-off-after")) {
            Add-LiveCase `
                -Cases $Cases `
                -Name "ch${channel}/${suffix}" `
                -Status "N/A" `
                -FailureReasons $Reason
        }
    }
}

function Register-FullTerminationUnconfirmed {
    # A subprocess whose termination could not be confirmed may still run
    # and write later, so every output it could affect stays unconfirmed
    # even if a later OFF readback succeeds. The throwing operation
    # annotates its scope (UnconfirmedChannels / SyncUnconfirmed); without
    # an annotation the caller's fallback scope applies.
    param(
        [Parameter(Mandatory = $true)]$Exception,
        [Parameter(Mandatory = $true)][ref]$UnconfirmedChannels,
        [Parameter(Mandatory = $true)][ref]$SyncOffUnconfirmed,
        [int[]]$FallbackChannels = @(),
        [bool]$FallbackSync = $false
    )
    if (-not $Exception.Data['TerminationUnconfirmed']) { return $false }
    $hasScope = $Exception.Data.Contains('UnconfirmedChannels') -or
        $Exception.Data.Contains('SyncUnconfirmed')
    $affected = if ($hasScope) { @($Exception.Data['UnconfirmedChannels']) } else { @($FallbackChannels) }
    $syncAffected = if ($hasScope) { [bool]$Exception.Data['SyncUnconfirmed'] } else { $FallbackSync }
    foreach ($channel in $affected) {
        if ($channel -gt 0 -and $channel -notin $UnconfirmedChannels.Value) {
            $UnconfirmedChannels.Value = @($UnconfirmedChannels.Value) + $channel
        }
    }
    if ($syncAffected) { $SyncOffUnconfirmed.Value = $true }
    return $true
}

function Invoke-FullCommand {
    param([string]$Name, [string[]]$Arguments, [int]$Channel = 0)

    $args = @($Arguments) + $liveCommon
    if ($Channel -gt 0) { $args += @('--channel', [string]$Channel) }
    try {
        $invocation = Invoke-WavegenJson -Name $Name -CliArguments $args `
            -ArtifactDirectory (Join-Path $run.Private (New-SafeCaseName $Name)) -VisaLibrary $fullVisaLibrary
    } catch {
        if ($_.Exception.Data['TerminationUnconfirmed']) {
            if ($Arguments[0] -eq 'sync-output') {
                $_.Exception.Data['UnconfirmedChannels'] = @()
                $_.Exception.Data['SyncUnconfirmed'] = $true
            } elseif ($Channel -gt 0) {
                $_.Exception.Data['UnconfirmedChannels'] = @($Channel)
                $_.Exception.Data['SyncUnconfirmed'] = $false
            } elseif ($Arguments[0] -eq 'output' -and 'all' -in $Arguments) {
                $_.Exception.Data['UnconfirmedChannels'] = @(1, 2)
                $_.Exception.Data['SyncUnconfirmed'] = $false
            } elseif ($Arguments[0] -eq 'read-errors') {
                # Error-queue reads only query and drain the queue; they
                # never change an output, so even a subprocess that may
                # still run cannot invalidate safe-off evidence. The
                # explicit empty scope keeps every call site (initial,
                # per-case, cleanup, baseline, final) on this one rule:
                # the diagnostic fails, output evidence is untouched.
                $_.Exception.Data['UnconfirmedChannels'] = @()
                $_.Exception.Data['SyncUnconfirmed'] = $false
            }
        }
        throw
    }
    if ($invocation.Process.exit_code -ne 0) {
        $detail = $invocation.Process['cli_error']
        throw "$Name exited with code $($invocation.Process.exit_code). $detail".TrimEnd()
    }
    if ($null -ne $invocation.ParseError) { throw "$Name returned invalid JSON." }
    $payload = $invocation.Payload
    if ($payload.success -ne $true -or $payload.action -cne $Arguments[0] -or $payload.model -cne $targetCapabilityModel) { throw "$Name returned an unsuccessful or mismatched result." }
    if ($Channel -gt 0 -and [int]$payload.channel -ne $Channel) { throw "$Name returned a different channel." }
    return $payload
}

function Assert-FullBuiltinCatalog {
    param($Payload, [hashtable]$Expected)
    $truncated = $Payload.PSObject.Properties['catalog_truncated']
    if ($null -eq $truncated -or $truncated.Value -isnot [bool] -or $truncated.Value -ne $false) {
        throw 'Volatile catalog completeness could not be confirmed.'
    }
    $namesProperty = $Payload.PSObject.Properties['names']
    if ($null -eq $namesProperty -or $null -eq $namesProperty.Value) {
        throw 'Missing readback: names.'
    }
    $name = [string]$Expected['name']
    $path = [string]$Expected['path']
    $lower = $name.ToLowerInvariant()
    $accepted = @($lower, "$lower.arb", "$lower.barb", "$lower.seq")
    $candidates = @(foreach ($entry in @($namesProperty.Value)) {
        $text = [string]$entry
        $basename = ($text -split '[:/\\]')[-1].ToLowerInvariant()
        if ($basename -in $accepted) { $text }
    })
    if ($candidates.Count -eq 0) { throw 'Expected waveform is missing from the volatile catalog.' }
    if ($candidates.Count -ne 1) { throw 'Volatile catalog contains ambiguous matching waveforms.' }
    $target = $candidates[0]
    if ($target -ieq $name -or $target -ieq $path) { return }
    throw 'Volatile catalog entry does not match the expected built-in waveform.'
}

function Assert-FullReadback {
    param($Payload, [hashtable]$Expected, [int]$MainChannel = 0)
    if ($MainChannel -gt 0 -and $Expected['output_state'] -ceq 'off' -and
        'output_state' -in $Payload.PSObject.Properties.Name -and [string]$Payload.output_state -ceq 'on') {
        $readbackError = [InvalidOperationException]::new("Output OFF was not confirmed for CH${MainChannel}. Main output readback is ON.")
        $readbackError.Data['MainOutputOnChannel'] = $MainChannel
        throw $readbackError
    }
    foreach ($key in $Expected.Keys) {
        if ($key -eq 'builtin_catalog') {
            Assert-FullBuiltinCatalog -Payload $Payload -Expected $Expected[$key]
            continue
        }
        if ($key -notin $Payload.PSObject.Properties.Name -or $null -eq $Payload.$key) { throw "Missing readback: $key." }
        $value = $Expected[$key]
        if ($key -eq 'function') {
            $aliases = @{ SIN = @('SIN', 'SINUSOID'); SQU = @('SQU', 'SQUARE'); RAMP = @('RAMP'); TRI = @('TRI', 'TRIANGLE'); PULS = @('PULS', 'PULSE'); DC = @('DC'); NOIS = @('NOIS', 'NOISE'); PRBS = @('PRBS'); ARB = @('ARB') }
            if ([string]$Payload.$key -cnotin $aliases[$value]) { throw "Unexpected readback: $key." }
        } elseif ($key -eq 'names') {
            foreach ($entry in $value) {
                if (@($Payload.names) -notcontains $entry) { throw 'Expected waveform is missing from the volatile catalog.' }
            }
        } elseif ($value -is [bool]) {
            if ($Payload.$key -isnot [bool] -or $Payload.$key -ne $value) { throw "Unexpected value: $key." }
        } elseif ($value -is [string]) {
            if ([string]$Payload.$key -cne $value) { throw "Unexpected readback: $key." }
        } elseif (-not (Test-CloseNumber -Actual ([double]$Payload.$key) -Expected ([double]$value) -AbsoluteTolerance 0.000001 -RelativeTolerance 0.0001)) {
            throw "Readback outside tolerance: $key."
        }
    }
}

function Assert-SettingsReadback {
    param($Payload, [hashtable]$Expected, [int]$Channel)
    if ($null -eq $Payload) { throw 'Settings readback is missing.' }
    if ($Expected.ContainsKey('output_state')) {
        Assert-FullReadback -Payload $Payload -Expected @{ output_state = $Expected.output_state } -MainChannel $Channel
    }
    foreach ($key in $Expected.Keys) {
        $property = $Payload.PSObject.Properties[$key]
        if ($null -eq $property -or $null -eq $property.Value) { throw "Missing settings field: $key" }
        $actual = $property.Value
        $wanted = $Expected[$key]
        if ($wanted -is [bool]) {
            if ($actual -isnot [bool] -or $actual -ne $wanted) { throw "Settings mismatch: $key" }
        } elseif ($wanted -is [string]) {
            if ($actual -cne $wanted) { throw "Settings mismatch: $key" }
        } else {
            $difference = [math]::Abs([double]$actual - [double]$wanted)
            if ($difference -gt [math]::Max(1e-12, 1e-4 * [math]::Abs([double]$wanted))) { throw "Settings mismatch: $key" }
        }
    }
}

function Assert-AdvancedModeReadback {
    param($Payload, $Expected)
    if ($Payload.advanced_mode -cne $Expected.advanced_mode) {
        throw "Advanced Mode independent readback returned $($Payload.advanced_mode), expected $($Expected.advanced_mode)."
    }
    foreach ($key in $Expected.settings.Keys) {
        if ($key -notin $Payload.settings.PSObject.Properties.Name) {
            throw "Missing Advanced Mode setting: $key."
        }
        $wanted = $Expected.settings[$key]
        $actual = $Payload.settings.$key
        if ($wanted -is [array]) {
            $values = @($actual)
            if ($values.Count -ne $wanted.Count) { throw "Readback list length mismatch: $key." }
            for ($i = 0; $i -lt $wanted.Count; $i++) {
                if (-not (Test-CloseNumber -Actual ([double]$values[$i]) -Expected ([double]$wanted[$i]) -AbsoluteTolerance 0.000000000001 -RelativeTolerance 0.0001)) {
                    throw "Readback list mismatch: $key."
                }
            }
        } elseif ($wanted -is [string]) {
            if ([string]$actual -cne $wanted) { throw "Readback setting mismatch: $key." }
        } elseif ($key -eq 'count') {
            if ($actual -isnot [int] -or $actual -ne $wanted) { throw "Readback count mismatch." }
        } elseif (-not (Test-CloseNumber -Actual ([double]$actual) -Expected ([double]$wanted) -AbsoluteTolerance 0.000000000001 -RelativeTolerance 0.0001)) {
            throw "Readback numeric mismatch: $key."
        }
    }
}

function Assert-FullErrorQueue {
    param([string]$Name)
    $payload = Invoke-FullCommand -Name $Name -Arguments @('read-errors', '--max-reads', '20')
    if ($payload.has_errors -ne $false -or $payload.empty_confirmed -ne $true -or $payload.limit_reached -ne $false) {
        $codes = if ('errors' -in $payload.PSObject.Properties.Name) { @($payload.errors | ForEach-Object { $_.code }) -join ', ' }
        throw "$Name was dirty or did not reach code 0 within bounded reads. Error codes: $codes"
    }
}

function Invoke-FullValidationReset {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [System.Collections.IDictionary]$SyncOff,
        [int[]]$Channels
    )

    $artifactDirectory = Join-Path $run.Private (New-SafeCaseName "$Name-reset")
    $stdoutPath = Join-Path $artifactDirectory 'stdout.txt'
    $code = @'
import json
import sys
from scripts._full_validation_reset import reset_for_live_full_validation

evidence = {}
try:
    reset_for_live_full_validation(sys.argv[1], sys.argv[2], sys.argv[3], evidence)
finally:
    print(json.dumps(evidence))
'@
    try {
        $process = Invoke-CapturedCommand -Name $Name -FilePath $Python `
            -Arguments @('-c', $code, $Resource, $backendName, $expectedModel) `
            -StdOutPath $stdoutPath `
            -StdErrPath (Join-Path $artifactDirectory 'stderr.txt') `
            -WorkingDirectory $repoRoot -CaptureInMemory:(-not $DebugArtifacts) -TimeoutSeconds 30 `
            -VisaLibrary $fullVisaLibrary
    } catch {
        if ($_.Exception.Data['TerminationUnconfirmed']) {
            # Reset affects every main output and Sync.
            $_.Exception.Data['UnconfirmedChannels'] = @($Channels)
            $_.Exception.Data['SyncUnconfirmed'] = $true
        }
        throw
    }
    $raw = if ($DebugArtifacts) { [IO.File]::ReadAllText($stdoutPath) } else { $process.stdout_text }
    try { $payload = $raw | ConvertFrom-Json -ErrorAction Stop } catch { $payload = $null }
    if ($payload -is [pscustomobject]) {
        foreach ($stage in @('before_reset', 'after_reset', 'failure_cleanup')) {
            $stageProperty = $payload.PSObject.Properties[$stage]
            if ($null -eq $stageProperty) {
                $SyncOff[$stage] = 'not-run'
            } elseif ($stageProperty.Value -is [bool]) {
                $SyncOff[$stage] = if ($stageProperty.Value) { 'confirmed' } else { 'unconfirmed' }
            }
        }
    }
    if ($process.exit_code -ne 0) {
        $failureMessage = "Full validation reset failed (exit code $($process.exit_code))."
        if ($payload -is [pscustomobject]) {
            $onChannel = $payload.PSObject.Properties['main_output_on_channel']
            $afterReset = $payload.PSObject.Properties['main_output_on_after_reset']
            if ($null -ne $onChannel -and ($onChannel.Value -is [int] -or $onChannel.Value -is [long]) -and
                $onChannel.Value -in $Channels -and $null -ne $afterReset -and $afterReset.Value -is [bool]) {
                $phase = if ($afterReset.Value) { 'after' } else { 'before' }
                $resetFailure = [InvalidOperationException]::new(
                    "$failureMessage CH$($onChannel.Value) output was ON $phase Full validation reset."
                )
                $resetFailure.Data['MainOutputOnChannel'] = [int]$onChannel.Value
                throw $resetFailure
            }
        }
        throw $failureMessage
    }
    if ($SyncOff.before_reset -ne 'confirmed' -or $SyncOff.after_reset -ne 'confirmed') {
        throw 'Full validation reset did not report confirmed Sync OFF before and after reset.'
    }
}

function Set-FullSafeOff {
    param([string]$Name, [int]$Channel)
    try {
        $payload = Invoke-FullCommand -Name "$Name-command" -Arguments @('output', '--state', 'off') -Channel $Channel
        Assert-FullReadback -Payload $payload -Expected @{ output_state = 'off' } -MainChannel $Channel
        $payload = Invoke-FullCommand -Name "$Name-status" -Arguments @('status') -Channel $Channel
        Assert-FullReadback -Payload $payload -Expected @{ output_state = 'off' } -MainChannel $Channel
    } catch {
        if ($_.Exception.Data['TerminationUnconfirmed']) {
            $_.Exception.Data['UnconfirmedChannels'] = @($Channel)
        }
        if ($_.Exception.Data['MainOutputOnChannel']) { throw }
        $wrapped = [InvalidOperationException]::new(
            "Output OFF was not confirmed for CH${Channel}. $($_.Exception.Message)")
        foreach ($key in @($_.Exception.Data.Keys)) {
            $wrapped.Data[$key] = $_.Exception.Data[$key]
        }
        throw $wrapped
    }
}

function Set-FullGroupSafeOff {
    # One Group OFF covers both channels: the command readback plus a
    # status readback per channel. Per-channel reasons ride on the thrown
    # exception so initial/final evidence stays precise, but an
    # unconfirmed subprocess termination marks both channels unconfirmed
    # because the process may still write to either output.
    # Safe-off action comes before evidence refinement: the first failure
    # (a channel explicitly ON, a query error, an unconfirmed
    # termination) stops further status queries so cleanup or the final
    # Group OFF is never delayed behind another channel's query timeout.
    # Evidence stays per-channel precise: a channel whose independent
    # status already confirmed OFF keeps empty reasons (PASS) when the
    # other channel fails, unless an unconfirmed termination covers it;
    # a channel confirmed OFF only by the command readback, whose
    # independent status was therefore not queried, is FAIL with that
    # exact reason, never PASS and never described as unconfirmed OFF.
    param([string]$Name)
    $reasons = @{
        1 = [System.Collections.Generic.List[string]]::new()
        2 = [System.Collections.Generic.List[string]]::new()
    }
    $commandConfirmedOff = @{ 1 = $false; 2 = $false }
    $statusConfirmedOff = @{ 1 = $false; 2 = $false }
    $terminationUnconfirmed = $false
    $mainOnChannel = 0
    $commandFailed = $false
    try {
        $payload = Invoke-FullCommand -Name "$Name-command" -Arguments @('output', '--state', 'off', '--channel', 'all')
        foreach ($ch in @(1, 2)) {
            if ($payload.output_states."$ch" -eq 'off') {
                $commandConfirmedOff[$ch] = $true
            } else {
                if ($payload.output_states."$ch" -eq 'on' -and $mainOnChannel -eq 0) {
                    $mainOnChannel = $ch
                }
                $reasons[$ch].Add("Group OFF readback did not confirm CH$ch OFF.")
            }
        }
    } catch {
        $commandFailed = $true
        if ($_.Exception.Data['TerminationUnconfirmed']) { $terminationUnconfirmed = $true }
        if ($_.Exception.Data['MainOutputOnChannel']) {
            $mainOnChannel = [int]$_.Exception.Data['MainOutputOnChannel']
        }
        foreach ($ch in @(1, 2)) { $reasons[$ch].Add($_.Exception.Message) }
    }
    if (-not $commandFailed -and $reasons[1].Count -eq 0 -and $reasons[2].Count -eq 0) {
        foreach ($ch in @(1, 2)) {
            try {
                $state = Invoke-FullCommand -Name "$Name-ch$ch-status" -Arguments @('status') -Channel $ch
                Assert-FullReadback -Payload $state -Expected @{output_state='off'} -MainChannel $ch
                $statusConfirmedOff[$ch] = $true
            } catch {
                if ($_.Exception.Data['TerminationUnconfirmed']) { $terminationUnconfirmed = $true }
                if ($_.Exception.Data['MainOutputOnChannel']) {
                    $mainOnChannel = [int]$_.Exception.Data['MainOutputOnChannel']
                }
                $reasons[$ch].Add($_.Exception.Message)
                break
            }
        }
    }
    if ($reasons[1].Count -or $reasons[2].Count) {
        foreach ($ch in @(1, 2)) {
            if ($reasons[$ch].Count -gt 0 -or $statusConfirmedOff[$ch]) { continue }
            if ($commandConfirmedOff[$ch]) {
                $reasons[$ch].Add(
                    "Group OFF command readback confirmed CH$ch OFF, but independent status confirmation was not run: Group OFF stopped at the first failure so further safe-off action is not delayed.")
            } else {
                $reasons[$ch].Add(
                    "Safe OFF for CH$ch was not independently confirmed: Group OFF stopped at the first failure so further safe-off action is not delayed.")
            }
        }
    }
    if ($terminationUnconfirmed) {
        # The process may still write to either output, so even a channel
        # already confirmed OFF by status stays unconfirmed evidence.
        foreach ($ch in @(1, 2)) {
            if ($reasons[$ch].Count -eq 0) {
                $reasons[$ch].Add(
                    "Safe OFF for CH$ch remains unconfirmed after incomplete subprocess termination.")
            }
        }
    }
    if ($reasons[1].Count -or $reasons[2].Count) {
        $messages = @($reasons[1]) + @($reasons[2]) | Select-Object -Unique
        $failure = [InvalidOperationException]::new($messages -join ' ')
        $failure.Data['ChannelReasons'] = @{ 1 = @($reasons[1]); 2 = @($reasons[2]) }
        if ($terminationUnconfirmed) {
            $failure.Data['TerminationUnconfirmed'] = $true
            $failure.Data['UnconfirmedChannels'] = @(1, 2)
        }
        if ($mainOnChannel -gt 0) { $failure.Data['MainOutputOnChannel'] = $mainOnChannel }
        throw $failure
    }
}
function Set-FullSyncSafeOff {
    param([string]$Name)
    try {
        $payload = Invoke-FullCommand -Name $Name -Arguments @('sync-output', '--state', 'off')
        Assert-FullReadback -Payload $payload -Expected @{ sync_state = 'off'; readback_verified = $true }
    } catch {
        if ($_.Exception.Data['TerminationUnconfirmed']) {
            $_.Exception.Data['SyncUnconfirmed'] = $true
        }
        throw
    }
}

function Read-LiveConfirmation {
    param([string]$Prompt)

    if ([Console]::IsInputRedirected) {
        Write-Host 'Live validation requires interactive confirmation; redirected stdin is rejected.'
        return $false
    }
    return ((Read-Host $Prompt) -ceq '')
}

function Get-FullCaseEvidence {
    param($Recipe)

    $observation = if ($Recipe.PSObject.Properties['observation']) { $Recipe.observation }
    $requiresObservation = $null -ne $observation -or
        ($Recipe.PSObject.Properties['observation_required'] -and $Recipe.observation_required)
    return [ordered]@{
        channel = $Recipe.channel
        family = $Recipe.family
        required = $Recipe.required
        verification_method = if ($requiresObservation) { 'operator-observed-output' }
            elseif ($Recipe.family -in @('sync-configuration', 'sync-control')) { 'sync-readback-and-main-output-status' }
            else { 'cli-result-and-instrument-status' }
        evidence_level = $null
        cleanup_status = 'not-run'
        sync_reset_off = $null
        sync_cleanup_status = $null
        manual_observation = if ($requiresObservation) {
            [ordered]@{
                expected = if ($observation -is [System.Collections.IDictionary]) { $observation['expected'] } else { $null }
                response = 'not-completed'
            }
        } else { $null }
    }
}

function Invoke-FullLiveCases {
    param([int[]]$Channels, [bool]$CanRun)

    $unconfirmedChannels = @()
    $mainOffByChannel = @{}
    $dualAttempted = $false
    $syncOffUnconfirmed = $false

    try {
        $name = 'sync/initial-safe-off'
        $reasons = @()
        try { Set-FullSyncSafeOff -Name $name }
        catch {
            [void](Register-FullTerminationUnconfirmed -Exception $_.Exception `
                -UnconfirmedChannels ([ref]$unconfirmedChannels) `
                -SyncOffUnconfirmed ([ref]$syncOffUnconfirmed) -FallbackSync $true)
            $reasons += "Sync OFF was not confirmed. $($_.Exception.Message)"; $CanRun = $false
        }
        Add-LiveCase -Cases $cases -Name $name -Status $(if ($reasons.Count) { 'FAIL' } else { 'PASS' }) -FailureReasons $reasons
        if ($Channels.Count -eq 2) {
            # One Group OFF confirms both channels; record each channel's
            # evidence from that single operation.
            $initialReasons = @{ 1 = @(); 2 = @() }
            foreach ($channel in $Channels) { $mainOffByChannel[$channel] = $false }
            $initialGroupConfirmed = $false
            try {
                Set-FullGroupSafeOff -Name 'group/initial-safe-off'
                $initialGroupConfirmed = $true
                foreach ($channel in $Channels) {
                    $mainOffByChannel[$channel] = $channel -notin $unconfirmedChannels
                }
            } catch {
                [void](Register-FullTerminationUnconfirmed -Exception $_.Exception `
                    -UnconfirmedChannels ([ref]$unconfirmedChannels) `
                    -SyncOffUnconfirmed ([ref]$syncOffUnconfirmed) `
                    -FallbackChannels $Channels)
                $channelReasons = $_.Exception.Data['ChannelReasons']
                foreach ($channel in $Channels) {
                    if ($channelReasons -and $channelReasons[$channel].Count) {
                        $initialReasons[$channel] = @($channelReasons[$channel])
                    } elseif ($channelReasons) {
                        $initialReasons[$channel] = @()
                    } else {
                        $initialReasons[$channel] = @($_.Exception.Message)
                    }
                    $mainOffByChannel[$channel] =
                        $initialReasons[$channel].Count -eq 0 -and
                        $channel -notin $unconfirmedChannels
                }
                $CanRun = $false
            }
            if ($initialGroupConfirmed) {
                # The error queue is a diagnostic on top of confirmed
                # safe-off: its failure fails this stage and stops the
                # cases, but the confirmed OFF state (and therefore the
                # final safe-off order) is unchanged, exactly as at the
                # cleanup, baseline, and final call sites.
                try { Assert-FullErrorQueue -Name 'group/initial-safe-off-errors' }
                catch {
                    [void](Register-FullTerminationUnconfirmed -Exception $_.Exception `
                        -UnconfirmedChannels ([ref]$unconfirmedChannels) `
                        -SyncOffUnconfirmed ([ref]$syncOffUnconfirmed) `
                        -FallbackChannels $Channels)
                    foreach ($channel in $Channels) {
                        $initialReasons[$channel] = @($_.Exception.Message)
                    }
                    $CanRun = $false
                }
            }
            foreach ($channel in $Channels) {
                Add-LiveCase -Cases $cases -Name "ch${channel}/initial-safe-off" `
                    -Status $(if ($initialReasons[$channel].Count) { 'FAIL' } else { 'PASS' }) `
                    -FailureReasons $initialReasons[$channel]
            }
        } else {
            foreach ($channel in $Channels) {
                $name = "ch${channel}/initial-safe-off"
                $reasons = @()
                $initialOffConfirmed = $false
                try {
                    Set-FullSafeOff -Name $name -Channel $channel
                    $initialOffConfirmed = $true
                    $mainOffByChannel[$channel] = $channel -notin $unconfirmedChannels
                }
                catch {
                    [void](Register-FullTerminationUnconfirmed -Exception $_.Exception `
                        -UnconfirmedChannels ([ref]$unconfirmedChannels) `
                        -SyncOffUnconfirmed ([ref]$syncOffUnconfirmed) `
                        -FallbackChannels @($channel))
                    $reasons += $_.Exception.Message; $CanRun = $false
                }
                if ($initialOffConfirmed) {
                    try { Assert-FullErrorQueue -Name "$name-errors" }
                    catch {
                        [void](Register-FullTerminationUnconfirmed -Exception $_.Exception `
                            -UnconfirmedChannels ([ref]$unconfirmedChannels) `
                            -SyncOffUnconfirmed ([ref]$syncOffUnconfirmed) `
                            -FallbackChannels @($channel))
                        $reasons += $_.Exception.Message; $CanRun = $false
                    }
                }
                Add-LiveCase -Cases $cases -Name $name -Status $(if ($reasons.Count) { 'FAIL' } else { 'PASS' }) -FailureReasons $reasons
            }
        }
        foreach ($recipe in @($fullInventory)) {
            $evidence = Get-FullCaseEvidence $recipe
            if (-not $CanRun) {
                Add-LiveCase -Cases $cases -Name $recipe.name -Status 'N/A' -Evidence $evidence `
                    -FailureReasons 'A required prerequisite or prior case failed.'
                continue
            }
            $channel = $recipe.channel
            $dualRecipe = [bool]$recipe.PSObject.Properties['dual_channel']
            $recipeChannels = if ($dualRecipe) { @(1, 2) } else { @($channel) }
            foreach ($tested in $recipeChannels) { if ($tested -notin $channelsTested) { [void]$channelsTested.Add($tested) } }
            if ($dualRecipe) { $dualAttempted = $true }
            $observation = if ($recipe.PSObject.Properties['observation']) { $recipe.observation }
            $requiresObservation = $null -ne $evidence.manual_observation
            $allowOutputOn = $recipe.PSObject.Properties['allow_output_on'] -and
                $recipe.allow_output_on -is [bool] -and $recipe.allow_output_on
            $holdSeconds = if ($recipe.PSObject.Properties['hold_seconds']) { $recipe.hold_seconds } else { 0 }
            $reasons = @()
            $cleanupReasons = @()
            $mainOnAttempted = $false
            $unexpectedMainOnChannel = 0
            $syncOnInFlight = $false
            try {
                if ($requiresObservation -and (
                    $observation -isnot [System.Collections.IDictionary] -or
                    $observation['input'] -notin @('external-trigger', 'external-gate') -or
                    $observation['idle'] -notin @('low', 'high') -or
                    [string]::IsNullOrWhiteSpace($observation['action']) -or
                    [string]::IsNullOrWhiteSpace($observation['expected']) -or
                    $observation['seconds'] -isnot [int] -or $observation['seconds'] -le 0
                )) {
                    throw 'Required external observation definition is missing or incomplete.'
                }
                if ($Channels.Count -eq 2) {
                    foreach ($checked in $Channels) { $mainOffByChannel[$checked] = $false }
                    Set-FullGroupSafeOff -Name "$($recipe.name)/before"
                    foreach ($checked in $Channels) {
                        $mainOffByChannel[$checked] = $checked -notin $unconfirmedChannels
                    }
                } else {
                    foreach ($checked in (@($channel) + @($Channels | Where-Object { $_ -ne $channel }))) {
                        $stage = if ($checked -eq $channel) { 'before' } else { "before-ch$checked" }
                        $mainOffByChannel[$checked] = $false
                        Set-FullSafeOff -Name "$($recipe.name)/$stage" -Channel $checked
                        $mainOffByChannel[$checked] = $checked -notin $unconfirmedChannels
                    }
                }
                Assert-FullErrorQueue -Name "$($recipe.name)/before-errors"
                $evidence.sync_reset_off = [ordered]@{
                    before_reset = 'unreported'
                    after_reset = 'unreported'
                    failure_cleanup = 'unreported'
                }
                foreach ($checked in $Channels) { $mainOffByChannel[$checked] = $false }
                Invoke-FullValidationReset -Name "$($recipe.name)/reset" -SyncOff $evidence.sync_reset_off -Channels $Channels
                foreach ($checked in $Channels) {
                    $state = Invoke-FullCommand -Name "$($recipe.name)/reset-ch$checked" -Arguments @('status') -Channel $checked
                    Assert-FullReadback -Payload $state -Expected @{ output_state = 'off' } -MainChannel $checked
                    $mainOffByChannel[$checked] = $true
                }
                Assert-FullErrorQueue -Name "$($recipe.name)/reset-errors"
                if ($requiresObservation) {
                    Write-Host ""
                    Write-Host "$targetCapabilityModel CH${channel} - $($recipe.name)"
                    Write-Host "Connect the front-panel CH$channel Output BNC to a scope with a 50-ohm termination."
                    Write-Host 'Use the chassis-referenced rear-panel Ext Trig BNC. Confirm Trigger Out is disabled before connecting the external source.'
                    Write-Host "Check grounding and the Ext Trig input limits in the $targetCapabilityModel manual."
                    Write-Host "Set the source to $($observation.idle) and hold that level until prompted."
                    Write-Host "Configuration: $($recipe.steps[0].arguments -join ' ')"
                    Write-Host "Expected: $($observation.expected)"
                    if (-not (Read-LiveConfirmation 'Press Enter when ready, type Skip if equipment is unavailable, or Ctrl+C to cancel')) {
                        throw 'Operator preparation was not confirmed.'
                    }
                }
                $index = 0
                foreach ($step in $recipe.steps) {
                    $index += 1
                    $name = "$($recipe.name)/step$index"
                    $command = $step.arguments[0]
                    if ($command -eq 'clear-arbitrary-memory') {
                        if ([Console]::IsInputRedirected) {
                            throw 'Arbitrary Clear requires independent interactive confirmation.'
                        }
                        Write-Host "WARNING: This clears ALL volatile segments and sequences on CH$channel."
                        $clearApproval = Read-Host "Type CLEAR to authorize this channel's destructive memory clear"
                        if ($clearApproval -cne 'CLEAR') {
                            throw 'Arbitrary Clear was not explicitly authorized; no Clear command was sent.'
                        }
                    }
                    $turningOn = $command -eq 'output' -and $step.arguments[2] -eq 'on'
                    if ($command -eq 'run-software-sequence') {
                        $document = Get-Content -LiteralPath $step.arguments[2] -Raw -Encoding UTF8 | ConvertFrom-Json
                        $turningOn = (Get-SoftwareSequenceIntent $document).output_on
                    } elseif ($recipe.family -eq 'basic-workflows') {
                        $turningOn = $step.workflow_intent.output_on
                    }
                    if ($turningOn -and -not $allowOutputOn) {
                        throw 'Output ON requires explicit authorization in the validation case.'
                    }
                    $turningSyncOn = $command -eq 'sync-output' -and $step.arguments[2] -eq 'on'
                    if ($turningSyncOn -and $recipe.family -cne 'sync-control') {
                        throw 'Sync ON is restricted to its dedicated control case.'
                    }
                    if ($command -eq 'trigger' -and $holdSeconds -gt 0) {
                        Start-Sleep -Seconds 2
                        Write-Host 'Sending Bus trigger.'
                    }
                    $commandChannel = if (Test-ValidationCommandUsesChannel $command) { $channel } else { 0 }
                    if ($turningOn) {
                        $mainOnAttempted = $true
                        foreach ($affected in $recipeChannels) { $mainOffByChannel[$affected] = $false }
                    }
                    $syncOnInFlight = $turningSyncOn
                    $result = Invoke-FullCommand -Name $name -Arguments $step.arguments -Channel $commandChannel
                    $syncOnInFlight = $false
                    if ($command -eq 'status') {
                        Assert-FullReadback -Payload $result -Expected @{ output_state = 'off' } -MainChannel $channel
                    }
                    if ($command -eq 'run-software-sequence') {
                        Assert-SoftwareSequenceResult -Payload $result -Intent $step.sequence_intent -Channel $channel
                    } elseif ($recipe.family -eq 'basic-workflows') {
                        Assert-BasicWorkflowResult -Payload $result -Intent $step.workflow_intent -Channel $channel
                    }
                    Assert-FullReadback -Payload $result -Expected $step.result
                    if ($command -eq 'phase-sync' -and $result.phase_settings_preserved -ne $true) { throw 'Phase sync was not confirmed.' }
                    if ($recipe.family -eq 'arbitrary' -and $recipe.name -like '*/arbitrary-clear' -and
                        $command -eq 'list-arbitrary-memory' -and $index -eq $recipe.steps.Count) {
                        $uploadArguments = @($recipe.steps[0].arguments)
                        $uploadedName = $uploadArguments[[array]::IndexOf($uploadArguments, '--name') + 1]
                        if (@($result.names) -contains $uploadedName) {
                            throw 'Volatile Clear was not confirmed: the synthetic waveform remains in the catalog.'
                        }
                    }
                    if ('advanced_expected' -in $step.PSObject.Properties.Name) {
                        $advanced = Invoke-FullCommand -Name "$name-advanced-readback" -Arguments @('readback-advanced') -Channel $channel
                        Assert-AdvancedModeReadback -Payload $advanced -Expected $step.advanced_expected
                    }
                    if ('settings_expected' -in $step.PSObject.Properties.Name) {
                        $intent = $step.settings_expected
                        $readbackChannel = if ($intent.command -eq 'readback-sync') { 0 } else { $channel }
                        $observed = Invoke-FullCommand -Name "$name-settings-readback" -Arguments @($intent.command) -Channel $readbackChannel
                        if ($intent.ContainsKey('function') -and $observed.function -cne $intent.function) { throw 'Waveform function mismatch.' }
                        if ($intent.ContainsKey('source_channel') -and $observed.source_channel -ne $intent.source_channel) { throw 'Sync source mismatch.' }
                        Assert-SettingsReadback -Payload $observed.settings -Expected $intent.settings -Channel $channel
                    }
                    $expected = @{ output_state = 'off' }
                    foreach ($key in $step.readback.Keys) { $expected[$key] = $step.readback[$key] }
                    $payload = Invoke-FullCommand -Name "$name-readback" -Arguments @('status') -Channel $channel
                    Assert-FullReadback -Payload $payload -Expected $expected -MainChannel $channel
                    foreach ($other in @($Channels | Where-Object { $_ -ne $channel })) {
                        $mainOffByChannel[$other] = $false
                        $payload = Invoke-FullCommand -Name "$name-other-ch$other" -Arguments @('status') -Channel $other
                        Assert-FullReadback -Payload $payload -Expected @{ output_state = 'off' } -MainChannel $other
                        $mainOffByChannel[$other] = $true
                    }
                    Assert-FullErrorQueue -Name "$name-errors"
                }
                if ($requiresObservation) {
                    Write-Host $observation.action
                    Write-Host "Observe CH$channel for $($observation.seconds) seconds. Output will then turn off."
                    Start-Sleep -Seconds $observation.seconds
                } elseif ($holdSeconds -gt 0) {
                    Start-Sleep -Seconds $holdSeconds
                }
            } catch {
                $reasons += $_.Exception.Message
                $unexpectedMainOnChannel = [int]$_.Exception.Data['MainOutputOnChannel']
                [void](Register-FullTerminationUnconfirmed -Exception $_.Exception `
                    -UnconfirmedChannels ([ref]$unconfirmedChannels) `
                    -SyncOffUnconfirmed ([ref]$syncOffUnconfirmed) `
                    -FallbackChannels $(if ($syncOnInFlight) { @() } else { $recipeChannels }) `
                    -FallbackSync $true)
            } finally {
                # Safe-off priority is the same at every stage: while a
                # main output is known ON, not confirmed OFF, or covered
                # by an unconfirmed termination, the next instrument
                # operation is a main-output OFF retry. Sync OFF (which
                # can wait out its own timeout) never queues ahead of it;
                # a deferred Sync cleanup is recorded unconfirmed and the
                # final stage still processes Sync after the final
                # main-output safe-off.
                $cleanupOrder = if ($mainOnAttempted -or $unexpectedMainOnChannel -eq $channel -or
                    $unconfirmedChannels.Count) {
                    @($channel, 0)
                } else { @(0, $channel) }
                if ($unexpectedMainOnChannel -gt 0 -and $unexpectedMainOnChannel -ne $channel) {
                    $cleanupOrder = @($unexpectedMainOnChannel) + $cleanupOrder
                }
                $mainOffConfirmed = $true
                $deferSyncCleanup = $false
                if ($Channels.Count -eq 2) {
                    foreach ($affected in $Channels) { $mainOffByChannel[$affected] = $false }
                    try {
                        Set-FullGroupSafeOff -Name "$($recipe.name)/cleanup-group"
                        foreach ($affected in $Channels) { $mainOffByChannel[$affected] = $affected -notin $unconfirmedChannels }
                    } catch {
                        [void](Register-FullTerminationUnconfirmed -Exception $_.Exception `
                            -UnconfirmedChannels ([ref]$unconfirmedChannels) `
                            -SyncOffUnconfirmed ([ref]$syncOffUnconfirmed) `
                            -FallbackChannels $Channels)
                        $mainOffConfirmed = $false; $cleanupReasons += $_.Exception.Message
                        # Immediate retry: nothing, Sync included, runs
                        # between a failed cleanup Group OFF and this.
                        try {
                            Set-FullGroupSafeOff -Name "$($recipe.name)/cleanup-group-retry"
                            foreach ($affected in $Channels) { $mainOffByChannel[$affected] = $affected -notin $unconfirmedChannels }
                            if (-not $unconfirmedChannels.Count) { $mainOffConfirmed = $true }
                        } catch {
                            [void](Register-FullTerminationUnconfirmed -Exception $_.Exception `
                                -UnconfirmedChannels ([ref]$unconfirmedChannels) `
                                -SyncOffUnconfirmed ([ref]$syncOffUnconfirmed) `
                                -FallbackChannels $Channels)
                            $cleanupReasons += $_.Exception.Message
                            $deferSyncCleanup = $true
                        }
                    }
                    $cleanupOrder = @(0)
                }
                foreach ($checked in $cleanupOrder) {
                    if ($checked -eq 0) {
                        if ($deferSyncCleanup -or $unconfirmedChannels.Count) {
                            $evidence.sync_cleanup_status = 'unconfirmed'
                            $cleanupReasons += 'Sync OFF cleanup was deferred until after the final main-output safe-off because main-output OFF was not confirmed.'
                            continue
                        }
                        try {
                            Set-FullSyncSafeOff -Name "$($recipe.name)/cleanup-sync"
                            $evidence.sync_cleanup_status = 'confirmed'
                        } catch {
                            [void](Register-FullTerminationUnconfirmed -Exception $_.Exception `
                                -UnconfirmedChannels ([ref]$unconfirmedChannels) `
                                -SyncOffUnconfirmed ([ref]$syncOffUnconfirmed) `
                                -FallbackSync $true)
                            $evidence.sync_cleanup_status = 'unconfirmed'
                            $cleanupReasons += "Sync OFF was not confirmed. $($_.Exception.Message)"
                        }
                    } else {
                        $stage = if ($checked -eq $channel) { 'cleanup' } else { "cleanup-ch$checked" }
                        $mainOffByChannel[$checked] = $false
                        try {
                            Set-FullSafeOff -Name "$($recipe.name)/$stage" -Channel $checked
                            $mainOffByChannel[$checked] = $checked -notin $unconfirmedChannels
                        } catch {
                            [void](Register-FullTerminationUnconfirmed -Exception $_.Exception `
                                -UnconfirmedChannels ([ref]$unconfirmedChannels) `
                                -SyncOffUnconfirmed ([ref]$syncOffUnconfirmed) `
                                -FallbackChannels @($checked))
                            $mainOffConfirmed = $false
                            $cleanupReasons += $_.Exception.Message
                            # Same immediate-retry rule as Group OFF.
                            try {
                                Set-FullSafeOff -Name "$($recipe.name)/$stage-retry" -Channel $checked
                                $mainOffByChannel[$checked] = $checked -notin $unconfirmedChannels
                                if (-not $unconfirmedChannels.Count) { $mainOffConfirmed = $true }
                            } catch {
                                [void](Register-FullTerminationUnconfirmed -Exception $_.Exception `
                                    -UnconfirmedChannels ([ref]$unconfirmedChannels) `
                                    -SyncOffUnconfirmed ([ref]$syncOffUnconfirmed) `
                                    -FallbackChannels @($checked))
                                $cleanupReasons += $_.Exception.Message
                                $deferSyncCleanup = $true
                            }
                        }
                    }
                }
                if ($mainOffConfirmed -and -not $deferSyncCleanup -and
                    -not $unconfirmedChannels.Count) {
                    try { Assert-FullErrorQueue -Name "$($recipe.name)/cleanup-errors" }
                    catch {
                        [void](Register-FullTerminationUnconfirmed -Exception $_.Exception `
                            -UnconfirmedChannels ([ref]$unconfirmedChannels) `
                            -SyncOffUnconfirmed ([ref]$syncOffUnconfirmed) `
                            -FallbackChannels $recipeChannels -FallbackSync $true)
                        $cleanupReasons += $_.Exception.Message
                    }
                }
                foreach ($affected in $Channels) {
                    if ($affected -in $unconfirmedChannels) {
                        $cleanupReasons += "Safe OFF for CH$affected remains unconfirmed after incomplete subprocess termination."
                    }
                }
                if ($syncOffUnconfirmed) {
                    # An OFF readback cannot rule out a write from a process that may still run.
                    $evidence.sync_cleanup_status = 'unconfirmed'
                    $cleanupReasons += 'Sync OFF remains unconfirmed after incomplete subprocess termination.'
                }
                $evidence.cleanup_status = if ($cleanupReasons.Count) { 'FAIL' } else { 'PASS' }
                $reasons += $cleanupReasons | ForEach-Object { "Cleanup: $_" }
            }
            if ($requiresObservation -and -not $reasons.Count) {
                Write-Host 'Disable and disconnect the external source before answering.'
                $answer = $null
                try { $answer = Read-Host 'Did you observe the expected behavior? Enter Yes or No' }
                catch { $reasons += 'Operator observation was interrupted.' }
                if ($answer -ieq 'Yes') {
                    $evidence.manual_observation.response = 'yes'
                } elseif ($answer -ieq 'No') {
                    $evidence.manual_observation.response = 'no'
                    $reasons += 'Operator did not observe the expected behavior.'
                } else {
                    $reasons += 'Required observation was not confirmed.'
                }
            }
            if (-not $reasons.Count) {
                $evidence.evidence_level = if ($requiresObservation -or $mainOnAttempted -or $recipe.family -eq 'sync-control') { 'live-functional' } else { 'live-config' }
            }
            Add-LiveCase -Cases $cases -Name $recipe.name -Evidence $evidence `
                -Status $(if ($reasons.Count) { 'FAIL' } else { 'PASS' }) -FailureReasons $reasons
            if ($reasons.Count) {
                $CanRun = $false
                if ($dualRecipe) {
                    Write-Warning 'Dual-channel case failed. Later cases are not executed; topology may remain configured. Confirm both outputs OFF before explicitly releasing topology.'
                }
            }
        }
    } finally {
        # Recheck unconfirmed main outputs before global Sync (channel 0).
        # On dual-channel instruments one Group OFF covers both channels;
        # each channel's final evidence comes from that single operation
        # plus any unconfirmed-termination record.
        $runFinalSync = {
            $reasons = @()
            try { Set-FullSyncSafeOff -Name 'sync/final-safe-off' }
            catch {
                [void](Register-FullTerminationUnconfirmed -Exception $_.Exception `
                    -UnconfirmedChannels ([ref]$unconfirmedChannels) `
                    -SyncOffUnconfirmed ([ref]$syncOffUnconfirmed) -FallbackSync $true)
                $reasons += "Sync OFF was not confirmed. $($_.Exception.Message)"
            }
            if ($syncOffUnconfirmed) {
                $reasons += 'Sync OFF remains unconfirmed after incomplete subprocess termination.'
            }
            Add-LiveCase -Cases $cases -Name 'sync/final-safe-off' `
                -Status $(if ($reasons.Count) { 'FAIL' } else { 'PASS' }) -FailureReasons $reasons
        }
        if ($Channels.Count -eq 2) {
            $runFinalGroup = {
                $finalReasons = @{ 1 = @(); 2 = @() }
                try { Set-FullGroupSafeOff -Name 'group/final-safe-off' }
                catch {
                    [void](Register-FullTerminationUnconfirmed -Exception $_.Exception `
                        -UnconfirmedChannels ([ref]$unconfirmedChannels) `
                        -SyncOffUnconfirmed ([ref]$syncOffUnconfirmed) `
                        -FallbackChannels $Channels)
                    $channelReasons = $_.Exception.Data['ChannelReasons']
                    foreach ($channel in $Channels) {
                        if ($channelReasons -and $channelReasons[$channel].Count) {
                            $finalReasons[$channel] = @($channelReasons[$channel])
                        } elseif ($channelReasons) {
                            $finalReasons[$channel] = @()
                        } else {
                            $finalReasons[$channel] = @($_.Exception.Message)
                        }
                    }
                    # Immediate retry before Sync or any later operation;
                    # the first failure's evidence above is retained even
                    # when the retry confirms OFF.
                    try { Set-FullGroupSafeOff -Name 'group/final-safe-off-retry' }
                    catch {
                        [void](Register-FullTerminationUnconfirmed -Exception $_.Exception `
                            -UnconfirmedChannels ([ref]$unconfirmedChannels) `
                            -SyncOffUnconfirmed ([ref]$syncOffUnconfirmed) `
                            -FallbackChannels $Channels)
                        $retryReasons = $_.Exception.Data['ChannelReasons']
                        foreach ($channel in $Channels) {
                            if ($retryReasons -and $retryReasons[$channel].Count) {
                                $finalReasons[$channel] += @($retryReasons[$channel])
                            } elseif (-not $retryReasons) {
                                $finalReasons[$channel] += @($_.Exception.Message)
                            }
                        }
                    }
                }
                foreach ($channel in $Channels) {
                    $reasons = @($finalReasons[$channel])
                    if ($channel -in $unconfirmedChannels) {
                        $reasons += "Safe OFF for CH$channel remains unconfirmed after incomplete subprocess termination."
                    }
                    Add-LiveCase -Cases $cases -Name "ch${channel}/final-safe-off" `
                        -Status $(if ($reasons.Count) { 'FAIL' } else { 'PASS' }) `
                        -FailureReasons $reasons
                }
            }
            if (@($Channels | Where-Object { -not $mainOffByChannel[$_] }).Count) {
                & $runFinalGroup
                & $runFinalSync
            } else {
                & $runFinalSync
                & $runFinalGroup
            }
        } else {
            $finalOffOrder = @($Channels | Where-Object { -not $mainOffByChannel[$_] }) +
                @(0) + @($Channels | Where-Object { $mainOffByChannel[$_] })
            foreach ($channel in $finalOffOrder) {
                if ($channel -eq 0) {
                    & $runFinalSync
                } else {
                    $name = "ch${channel}/final-safe-off"
                    $reasons = @()
                    try { Set-FullSafeOff -Name $name -Channel $channel }
                    catch {
                        [void](Register-FullTerminationUnconfirmed -Exception $_.Exception `
                            -UnconfirmedChannels ([ref]$unconfirmedChannels) `
                            -SyncOffUnconfirmed ([ref]$syncOffUnconfirmed) `
                            -FallbackChannels @($channel))
                        $reasons += $_.Exception.Message
                        # Immediate retry, same rule as Group OFF; the
                        # first failure's evidence is retained.
                        try { Set-FullSafeOff -Name "$name-retry" -Channel $channel }
                        catch {
                            [void](Register-FullTerminationUnconfirmed -Exception $_.Exception `
                                -UnconfirmedChannels ([ref]$unconfirmedChannels) `
                                -SyncOffUnconfirmed ([ref]$syncOffUnconfirmed) `
                                -FallbackChannels @($channel))
                            $reasons += $_.Exception.Message
                        }
                    }
                    if ($channel -in $unconfirmedChannels) {
                        $reasons += "Safe OFF for CH$channel remains unconfirmed after incomplete subprocess termination."
                    }
                    Add-LiveCase -Cases $cases -Name $name `
                        -Status $(if ($reasons.Count) { 'FAIL' } else { 'PASS' }) `
                        -FailureReasons $reasons
                }
            }
        }
    }
}

try {
    $modesSpecified = $PSBoundParameters.ContainsKey("Modes")
    $selectedModes = @(Resolve-SelectedValidationModes -Suite $Suite -Modes $Modes -Specified $modesSpecified)
    $targetProfile = Resolve-ValidationTarget -Target $Target
    $connectionName = $Connection.Trim().ToLowerInvariant()
    if ($connectionName -notin @("usb", "tcpip")) {
        throw "Unsupported connection '$Connection'. Use 'usb' or 'tcpip'."
    }
    if ([string]::IsNullOrWhiteSpace($Resource)) {
        throw "Resource is required and must be explicit."
    }
    $resourceMatches = if ($connectionName -eq "usb") {
        $Resource -match '^(?i)USB\d*::'
    } else {
        $Resource -match '^(?i)TCPIP\d*::'
    }
    if (-not $resourceMatches) {
        throw "Connection '$connectionName' does not match the explicit Resource prefix."
    }
    if ([string]::IsNullOrWhiteSpace($Backend)) {
        $backendName = "system"
    } else {
        $backendName = $Backend.Trim()
        if ($backendName.ToLowerInvariant() -eq "system") {
            $backendName = "system"
        }
    }
    if ($Suite -eq 'full') {
        if ($env:OS -ne 'Windows_NT' -or $PSVersionTable.PSEdition -ne 'Desktop') {
            throw 'Full requires Windows PowerShell Desktop on Windows.'
        }
        if ($backendName -cne 'system' -and -not ($backendName -ceq '@py' -and $connectionName -eq 'tcpip')) {
            throw 'Full supports Backend system for usb or tcpip, or @py for tcpip only.'
        }
    }
    if ($Suite -eq 'full' -and (Get-FullPath -Path $Python -BaseRoot $repoRoot) -ine (Join-Path $repoRoot '.venv\Scripts\python.exe')) {
        throw 'Full requires the project Python environment (.venv/Scripts/python.exe).'
    }
    if ($Suite -eq 'full') { $gitHead = Assert-FullGitRevision -ProjectRoot $repoRoot }
    $run = New-ValidationRunDirectory -RepoRoot $repoRoot -BaseRoot $OutputRoot
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 2
}

$Python = Get-FullPath -Path $Python -BaseRoot $repoRoot
$cases = [System.Collections.ArrayList]::new()
$channelsTested = [System.Collections.ArrayList]::new()
$expectedModel = [string]$targetProfile.model_id
$targetCapabilityModel = [string]$targetProfile.model
$fullVisaWrapper = if ($backendName -ceq 'system') { '@ivi' } else { $backendName }
$report = [pscustomobject][ordered]@{
    suite = $Suite
    selected_modes = if ($Suite -eq 'full') { @($selectedModes) } else { @() }
    applicable_modes = @()
    complete_mode_selection = $Suite -eq 'full' -and $selectedModes.Count -eq $script:FullValidationModes.Count
    schema_version = 1
    kind = "cli-live-check"
    status = "FAIL"
    target = $expectedModel
    expected_model = $expectedModel
    target_capability_model = $targetCapabilityModel
    reference_environment = if ($Suite -eq 'full') { "Windows PowerShell; project Python; explicit $($connectionName.ToUpperInvariant()) resource; Backend $backendName; explicit VISA wrapper $fullVisaWrapper" } else { $null }
    connection = $connectionName
    backend = $backendName
    resource = $Resource
    channel_count = $null
    channels_planned = @()
    channels_tested = @()
    package_version = Get-PackageVersion -ProjectRoot $repoRoot
    git_head = if ($Suite -eq 'full') { $gitHead } else { Get-GitHead -ProjectRoot $repoRoot }
    generated_at = (Get-Date).ToUniversalTime().ToString("o")
    execution_path = 'direct-cli'
    validation_mode = if ($PlanOnly) { "live-plan-only" } else { "live" }
    hardware_touched = $false
    visa_io_performed = $false
    resource_scan_performed = $false
    resource_guess_performed = $false
    planned_cases = @()
    cases = @()
    summary_counts = [ordered]@{ passed = 0; failed = 0; not_applicable = 0; total = 0 }
    artifact_mode = if ($DebugArtifacts) { 'debug' } else { 'minimal' }
}

if ($Suite -eq 'full') { $report | Add-Member -NotePropertyName git_clean -NotePropertyValue $true }
$powershellPath = (Get-Process -Id $PID).Path
$preflightDirectory = Join-Path $run.Private "preflight"
# Preflight artifacts keep the established _preflight/run_*/ layout.
# This run passes a unique run-directory suffix and a pointer path inside
# its own private directory; Preflight writes its run directory name
# there, so the report can be attributed to this run alone among
# historical or parallel runs sharing _preflight and located by exact
# path without enumerating _preflight (which may not be enumerable).
$preflightRoot = Join-Path $OutputRoot '_preflight'
$preflightRunSuffix = [Guid]::NewGuid().ToString('N').Substring(0, 16)
$preflightRunPointer = Join-Path $preflightDirectory 'run-directory.txt'
$preflightArguments = @(
    '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
    '-File', (Join-Path $PSScriptRoot 'preflight-cli.ps1'),
    '-Target', $expectedModel, '-Suite', $Suite, '-Python', $Python,
    '-OutputRoot', $preflightRoot, '-RunSuffix', $preflightRunSuffix,
    '-RunPointerPath', $preflightRunPointer
)
if ($DebugArtifacts) { $preflightArguments += '-DebugArtifacts' }
if ($Suite -eq 'full' -and $modesSpecified) { $preflightArguments += @('-Modes', ($selectedModes -join ',')) }
$preflightRoot = Get-FullPath -Path $preflightRoot -BaseRoot $repoRoot
$preflightProcess = $null
try {
    $preflightProcess = Invoke-CapturedCommand -Name 'preflight' -FilePath $powershellPath `
        -Arguments $preflightArguments -StdOutPath (Join-Path $preflightDirectory 'stdout.txt') `
        -StdErrPath (Join-Path $preflightDirectory 'stderr.txt') `
        -WorkingDirectory $repoRoot -CaptureInMemory:(-not $DebugArtifacts) -TimeoutSeconds 600 -KillProcessTree
    $preflightProcess.Remove('stdout_text')
    $preflightProcess.Remove('stderr_text')
    if ($preflightProcess.exit_code -eq 0) {
        Add-LiveCase -Cases $cases -Name "preflight" -Status PASS -Process $preflightProcess
    } else {
        $preflightReasons = @(Get-PreflightFailureReasons -PreflightRoot $preflightRoot `
            -RunSuffix $preflightRunSuffix -RunPointerPath $preflightRunPointer `
            -ExpectedModel $expectedModel -Resource $Resource)
        if ($preflightReasons.Count -eq 0) {
            $preflightReasons = @("Preflight exited with code $($preflightProcess.exit_code).")
        }
        Add-LiveCase `
            -Cases $cases `
            -Name "preflight" `
            -Status FAIL `
            -FailureReasons $preflightReasons `
            -Process $preflightProcess
    }
} catch {
    Add-LiveCase `
        -Cases $cases `
        -Name "preflight" `
        -Status FAIL `
        -FailureReasons $_.Exception.Message
}

if (@($cases | Where-Object { $_.name -eq "preflight" -and $_.status -eq "FAIL" }).Count -gt 0) {
    $report.cases = @($cases)
    $report.summary_counts = Get-SummaryCounts -Cases $cases
    $published = Publish-LiveArtifacts -Report $report -Run $run
    Write-CompletionSummary -Result FAIL -Run $run -ShareableAvailable $published
    exit 1
}

$capabilityInvocation = $null
$capabilityReasons = [System.Collections.ArrayList]::new()
$channelCount = $null
try {
    $capabilityInvocation = Invoke-WavegenJson `
        -Name "capabilities" `
        -CliArguments @("capabilities", "--model", $expectedModel, "--json") `
        -ArtifactDirectory (Join-Path $run.Private "capabilities")
    if ($capabilityInvocation.Process.exit_code -ne 0) {
        [void]$capabilityReasons.Add(
            "Command exited with code $($capabilityInvocation.Process.exit_code)."
        )
    } elseif ($null -ne $capabilityInvocation.ParseError) {
        [void]$capabilityReasons.Add("Invalid JSON output: $($capabilityInvocation.ParseError)")
    } else {
        $payload = $capabilityInvocation.Payload
        if ($payload.event -cne "capabilities") { [void]$capabilityReasons.Add("Unexpected capabilities event.") }
        if ($payload.selection.requested_model -cne $expectedModel) { [void]$capabilityReasons.Add("Requested model did not match the target.") }
        if ($payload.model.model_id -cne $expectedModel) { [void]$capabilityReasons.Add("Capability model ID did not match the target.") }
        if ($payload.model.canonical_model -cne $targetCapabilityModel) { [void]$capabilityReasons.Add("Capability profile model was unexpected.") }
        $resolvedCount = 0
        if (
            -not [int]::TryParse(
                [string]$payload.capabilities.channel_count,
                [ref]$resolvedCount
            ) -or
            $resolvedCount -lt 1 -or
            $resolvedCount -gt 64
        ) {
            [void]$capabilityReasons.Add("Capability channel_count was missing or unreasonable.")
        } else {
            $channelCount = $resolvedCount
        }
    }
} catch {
    [void]$capabilityReasons.Add($_.Exception.Message)
}

if ($capabilityReasons.Count -eq 0) {
    Add-LiveCase -Cases $cases -Name "capabilities" -Status PASS -Process $capabilityInvocation.Process
} else {
    Add-LiveCase `
        -Cases $cases `
        -Name "capabilities" `
        -Status FAIL `
        -FailureReasons @($capabilityReasons) `
        -Process $(if ($null -ne $capabilityInvocation) { $capabilityInvocation.Process } else { $null })
    Add-LiveCase `
        -Cases $cases `
        -Name "channel-live-validation" `
        -Status "N/A" `
        -FailureReasons "Authoritative channel_count is unavailable."
    $report.cases = @($cases)
    $report.summary_counts = Get-SummaryCounts -Cases $cases
    $published = Publish-LiveArtifacts `
        -Report $report `
        -Run $run
    Write-CompletionSummary -Result FAIL -Run $run -ShareableAvailable $published
    exit 1
}

$channels = @(1..$channelCount)
try {
    $applicableModes = if ($Suite -eq 'full') {
        @(Get-ApplicableValidationModes -Modes $selectedModes -Capabilities $payload.capabilities -RejectUnsupportedArbitrary:($modesSpecified) -ModelId $expectedModel)
    } else { @() }
    $fixtureDirectory = Join-Path $run.Private 'fixtures'
    $fixtures = if ($Suite -eq 'full' -and (
        @($applicableModes | Where-Object { $_ -in @('arbitrary', 'sequence') }).Count -gt 0 -or
        ('software-sequence' -in $applicableModes -and $payload.capabilities.max_arbitrary_sample_rate_hz -gt 0))) {
        New-ArbitraryValidationFixtures -Directory $fixtureDirectory
    } else { $null }
    $fullInventory = if ($Suite -eq 'full') {
        @(Get-FullValidationInventory -Channels $channels -Modes $applicableModes -ModelId $expectedModel -ArbitraryFixtures $fixtures -SequenceFixtureDirectory $fixtureDirectory)
    } else { @() }
} catch {
    Add-LiveCase -Cases $cases -Name 'mode-admission' -Status FAIL -FailureReasons $_.Exception.Message
    $report.cases = @($cases)
    $report.summary_counts = Get-SummaryCounts -Cases $cases
    $null = Publish-LiveArtifacts -Report $report -Run $run
    Write-CompletionSummary -Result FAIL -Run $run
    exit 2
}
$report.applicable_modes = @($applicableModes)
$plannedCases = @(Get-PlannedLiveCases -Channels $channels)
$report.channel_count = $channelCount
$report.channels_planned = $channels
$report.planned_cases = $plannedCases
if ($Suite -eq "full") { $report | Add-Member -NotePropertyName full_inventory -NotePropertyValue @($fullInventory) }
$resourceDisplay = if ($PlanOnly) {
    Protect-ArtifactText `
        -Text $Resource `
        -Resource $Resource `
        -RepoRoot $repoRoot `
        -PrivateRoot $run.Private
} else {
    $Resource
}

Write-Host ""
Write-Host "Wavegen Tool Live CLI Validation"
Write-Host ""
Write-Host "Target: $expectedModel"
Write-Host "Suite: $Suite"
if ($Suite -eq 'full') { Write-Host "Modes: $($applicableModes -join ', ')" }
if ($Suite -eq "full") { Write-Host "Reference environment: $($report.reference_environment)" }
Write-Host "Connection: $connectionName"
Write-Host "Backend: $backendName"
Write-Host "Resource: $resourceDisplay"
Write-Host "Channels: $($channels -join ', ')"
Write-Host ""
Write-Host "Validation cases:"
foreach ($caseName in $plannedCases) {
    Write-Host "  $caseName"
}
if ($Suite -eq 'full') {
    $observedCases = @($fullInventory | Where-Object { (Get-FullCaseEvidence $_).manual_observation } | ForEach-Object name)
    if ($observedCases.Count) {
        Write-Host "  External Trigger/Gate observations: $($observedCases -join ', ')"
    }
    foreach ($recipe in @($fullInventory | Where-Object { $_.steps[0].arguments[0] -eq 'run-software-sequence' })) {
        $intent = $recipe.steps[0].sequence_intent
        Write-Host "  $($recipe.name) intent - Output ON: $($intent.output_on), waveform uploads: $($intent.upload_count)"
    }
    foreach ($recipe in @($fullInventory | Where-Object family -eq 'basic-workflows')) {
        $intent = $recipe.steps[0].workflow_intent
        Write-Host "  $($recipe.name) intent - Output ON: $($intent.output_on), loops: $($intent.loop_count), wait: $($intent.wait_seconds) s"
    }
}
Write-Host ""
Write-Host "Representative waveform:"
Write-Host "  Function: Sine"
Write-Host "  Frequency: 1000 Hz"
Write-Host "  Amplitude: 0.1 Vpp"
Write-Host "  Offset: 0 V"
Write-Host "  Phase: 0 deg"
Write-Host "  Load: 50 ohm"
Write-Host ""
Write-Host "Safety:"
if ($Suite -eq 'full' -and 'burst' -in $applicableModes) {
    Write-Host '  - Nonzero Burst start phase cases use Contributor Validation and keep the output OFF.'
}
if ($Suite -eq 'full') {
    Write-Host "  - Main output is enabled only in explicitly authorized validation cases. Check that all connected loads and wiring are safe."
    if ($observedCases.Count) {
        Write-Host "  - Prepare a scope with a 50-ohm termination and a separate Ext Trig/Gate source for the listed CH1 cases."
        Write-Host "  - The rear-panel Ext Trig BNC is chassis-referenced. Follow the target model's input limits and grounding instructions."
        Write-Host "  - External Trigger/Gate cases require preparation and result confirmation."
    }
} else {
    Write-Host "  - Output ON will not be used."
}
Write-Host "  - Each exercised channel is forced OFF before configuration."
Write-Host "  - The runner commands each exercised channel OFF after validation."
Write-Host "  - Best-effort OFF cleanup is attempted after failures."
Write-Host "  - No resource scanning or guessing is performed."
if ($Suite -eq 'full') {
    Write-Host "  - Real Full resets the instrument before every independent case; all outputs are checked OFF before and after reset."
    Write-Host "  - The reset clears residual Tracking, Coupling, or Combine topology; previous instrument settings are not restored."
    if ($channelCount -eq 2) {
        Write-Host "  - Dual-channel safe-off uses Group OFF to confirm both outputs OFF at every stage."
    }
    if (-not $PlanOnly) {
        $report | Add-Member -NotePropertyName sync_reset_safety -NotePropertyValue ([ordered]@{
            warning = '*RST may briefly enable the front-panel Sync BNC. Check its wiring and disconnect any sensitive equipment before continuing.'
            wiring_confirmed = $false
        })
        Write-Host "  - WARNING: $($report.sync_reset_safety.warning)"
        if ('output' -in $applicableModes) {
            Write-Host '  - The Sync control case explicitly enables Sync before turning it OFF.'
        }
    }
} else {
    Write-Host "  - No reset, preset or recall is performed."
    Write-Host "  - Coupling or tracking is not changed automatically."
}
if ($Suite -eq 'full' -and 'arbitrary' -in $applicableModes) {
    Write-Host '  - Arbitrary Clear permanently removes ALL volatile waveforms and sequences on the selected channel.'
    Write-Host '  - In Real Live, each Clear case requires a separate typed CLEAR confirmation.'
}

if ($PlanOnly) {
    Write-Host ""
    Write-Host "Plan-only status:"
    Write-Host "  hardware_touched=false"
    Write-Host "  visa_io_performed=false"
    Write-Host "  No VISA session is opened and no Live SCPI is sent."
    $report.status = "PASS"
    $report.cases = @($cases)
    $report.summary_counts = Get-SummaryCounts -Cases $cases
    $published = Publish-LiveArtifacts `
        -Report $report `
        -Run $run
    if (-not $published -or $report.status -ne 'PASS') {
        Write-CompletionSummary -Result FAIL -Run $run -ShareableAvailable $published
        exit 1
    }
    Write-CompletionSummary -Result PLANNED -Run $run
    exit 0
}

Write-Host ""
$confirmed = $false
try {
    $prompt = if ($Suite -eq 'full') {
        'Press Enter to authorize Real Full and confirm main output loads and Sync BNC wiring are safe, or Ctrl+C to cancel'
    } else { 'Press Enter to begin Live validation, or Ctrl+C to cancel' }
    $confirmed = Read-LiveConfirmation $prompt
} catch {
    Write-Host 'Live confirmation was unavailable.'
} finally {
    if ($Suite -eq 'full') { $report.sync_reset_safety.wiring_confirmed = $confirmed }
    if (-not $confirmed) {
        $report.status = 'CANCELLED'
        $report.cases = @($cases)
        $report.summary_counts = Get-SummaryCounts -Cases $cases
        $published = Publish-LiveArtifacts -Report $report -Run $run
    }
}
if (-not $confirmed) {
    if (-not $published) {
        Write-CompletionSummary -Result FAIL -Run $run -ShareableAvailable $false
        exit 1
    }
    Write-CompletionSummary -Result CANCELLED -Run $run
    exit 2
}

$fullVisaLibrary = if ($Suite -eq 'full') { Get-FullVisaLibrary -Backend $backendName } else { '' }
$report.hardware_touched = $true
$report.visa_io_performed = $true
$liveCommon = @(
    "--validation-allow-pending-live-support",
    "--model", $expectedModel,
    "--resource", $Resource,
    "--backend", $backendName,
    "--json"
)
$identityPassed = $false
$stopChannels = $false
$detectedSensitiveValues = @()

$identityReasons = [System.Collections.ArrayList]::new()
$identityInvocation = $null
try {
    $identityInvocation = Invoke-WavegenJson `
        -Name "identity" `
        -CliArguments (@("identify") + $liveCommon) `
        -ArtifactDirectory (Join-Path $run.Private "identity") -VisaLibrary $fullVisaLibrary
    if ($identityInvocation.Process.exit_code -ne 0) {
        [void]$identityReasons.Add("Command exited with code $($identityInvocation.Process.exit_code).")
    } elseif ($null -ne $identityInvocation.ParseError) {
        [void]$identityReasons.Add("Invalid JSON output: $($identityInvocation.ParseError)")
    } else {
        $payload = $identityInvocation.Payload
        if ($payload.success -ne $true) { [void]$identityReasons.Add("Identity command did not succeed.") }
        if ($payload.model_supported -ne $true) { [void]$identityReasons.Add("Detected model was not admitted for validation.") }
        if ($payload.canonical_model_id -cne $expectedModel) { [void]$identityReasons.Add("Detected model did not exactly match the expected target.") }
        if ([string]$payload.model -cne $targetCapabilityModel) { [void]$identityReasons.Add("Detected canonical model was unexpected.") }
    }
} catch {
    [void]$identityReasons.Add($_.Exception.Message)
}

if ($identityReasons.Count -eq 0) {
    $identityPassed = $true
    Add-LiveCase -Cases $cases -Name "identity" -Status PASS -Process $identityInvocation.Process
    $report | Add-Member -NotePropertyName detected_model -NotePropertyValue $identityInvocation.Payload.model -Force
    $report | Add-Member -NotePropertyName detected_model_id -NotePropertyValue $identityInvocation.Payload.canonical_model_id -Force
    $report | Add-Member -NotePropertyName detected_identity -NotePropertyValue ([ordered]@{
        manufacturer = $identityInvocation.Payload.manufacturer
        model = $identityInvocation.Payload.model
        serial = $identityInvocation.Payload.serial
        firmware = $identityInvocation.Payload.firmware
    }) -Force
    if (-not [string]::IsNullOrWhiteSpace([string]$identityInvocation.Payload.serial)) {
        $detectedSensitiveValues = @([string]$identityInvocation.Payload.serial)
    }
} else {
    Add-LiveCase `
        -Cases $cases `
        -Name "identity" `
        -Status FAIL `
        -FailureReasons @($identityReasons) `
        -Process $(if ($null -ne $identityInvocation) { $identityInvocation.Process } else { $null })
    Add-LiveCase -Cases $cases -Name "baseline-error-drain" -Status "N/A" -FailureReasons "Identity did not pass."
    Add-RemainingChannelCases -Cases $cases -Channels $channels -Reason "Identity did not pass."
    if ($Suite -eq 'full') {
        foreach ($stage in @('initial-safe-off', 'final-safe-off')) {
            Add-LiveCase -Cases $cases -Name "sync/$stage" -Status 'N/A' -FailureReasons 'Identity did not pass; writes are not admitted.'
        }
        foreach ($channel in $channels) {
            foreach ($stage in @('initial-safe-off', 'final-safe-off')) {
                Add-LiveCase -Cases $cases -Name "ch${channel}/$stage" -Status 'N/A' -FailureReasons 'Identity did not pass; writes are not admitted.'
            }
        }
    }
    Add-LiveCase -Cases $cases -Name "final-error-queue" -Status "N/A" -FailureReasons "Identity did not pass."
}

if ($identityPassed) {
    $baselineReasons = [System.Collections.ArrayList]::new()
    $baselineInvocation = $null
    try {
        $baselineInvocation = Invoke-WavegenJson `
            -Name "baseline-error-drain" `
            -CliArguments (@("read-errors") + $liveCommon) `
            -ArtifactDirectory (Join-Path $run.Private "baseline-error-drain") -VisaLibrary $fullVisaLibrary
        if ($baselineInvocation.Process.exit_code -ne 0) {
            [void]$baselineReasons.Add("Command exited with code $($baselineInvocation.Process.exit_code).")
        } elseif ($null -ne $baselineInvocation.ParseError) {
            [void]$baselineReasons.Add("Invalid JSON output: $($baselineInvocation.ParseError)")
        } else {
            $payload = $baselineInvocation.Payload
            if ($payload.success -ne $true -or $payload.action -cne "read-errors") { [void]$baselineReasons.Add("Error drain command did not succeed.") }
            if ([string]$payload.model -cne $targetCapabilityModel) { [void]$baselineReasons.Add("Detected model changed during baseline drain.") }
            if ($payload.empty_confirmed -ne $true -or $payload.limit_reached -ne $false) { [void]$baselineReasons.Add("Error queue was not drained to a confirmed empty state.") }
        }
    } catch {
        [void]$baselineReasons.Add($_.Exception.Message)
    }
    if ($baselineReasons.Count -eq 0) {
        Add-LiveCase -Cases $cases -Name "baseline-error-drain" -Status PASS -Process $baselineInvocation.Process
    } else {
        Add-LiveCase `
            -Cases $cases `
            -Name "baseline-error-drain" `
            -Status FAIL `
            -FailureReasons @($baselineReasons) `
            -Process $(if ($null -ne $baselineInvocation) { $baselineInvocation.Process } else { $null })
        if ($Suite -eq "smoke") { Add-RemainingChannelCases -Cases $cases -Channels $channels -Reason "Baseline error drain did not pass." }
        $stopChannels = $true
    }

    if ($Suite -eq 'full') {
        $fullFinished = $false
        try {
            Invoke-FullLiveCases -Channels $channels -CanRun (-not $stopChannels)
            $fullFinished = $true
        } catch {
            Add-LiveCase -Cases $cases -Name 'full-runner' -Status FAIL -FailureReasons $_.Exception.Message
            $fullFinished = $true
        } finally {
            if (-not $fullFinished) {
                $report | Add-Member -NotePropertyName interrupted -NotePropertyValue $true
                $report.channels_tested = @($channelsTested)
                $report.cases = @($cases)
                $report.summary_counts = Get-SummaryCounts -Cases $cases
                $null = Publish-LiveArtifacts -Report $report -Run $run -ExtraSensitiveValues $detectedSensitiveValues
            }
        }
    }
    if (-not $stopChannels -and $Suite -eq 'smoke') {
        for ($channelIndex = 0; $channelIndex -lt $channels.Count; $channelIndex += 1) {
            $channel = $channels[$channelIndex]
            [void]$channelsTested.Add($channel)
            $channelFailed = $false
            $channelArguments = @("--channel", [string]$channel) + $liveCommon

            $beforeReasons = [System.Collections.ArrayList]::new()
            $beforeInvocation = $null
            try {
                $beforeInvocation = Invoke-WavegenJson `
                    -Name "ch${channel}/output-off-before" `
                    -CliArguments (@("output", "--state", "off") + $channelArguments) `
                    -ArtifactDirectory (Join-Path $run.Private "ch${channel}-output-off-before")
                if ($beforeInvocation.Process.exit_code -ne 0) { [void]$beforeReasons.Add("Command exited with code $($beforeInvocation.Process.exit_code).") }
                elseif ($null -ne $beforeInvocation.ParseError) { [void]$beforeReasons.Add("Invalid JSON output: $($beforeInvocation.ParseError)") }
                else {
                    $payload = $beforeInvocation.Payload
                    if ($payload.success -ne $true -or $payload.action -cne "output") { [void]$beforeReasons.Add("Output-off command did not succeed.") }
                    if ([string]$payload.model -cne $targetCapabilityModel) { [void]$beforeReasons.Add("Detected model changed.") }
                    if ([int]$payload.channel -ne $channel -or [string]$payload.output_state -cne "off") { [void]$beforeReasons.Add("Selected channel was not confirmed off.") }
                }
            } catch { [void]$beforeReasons.Add($_.Exception.Message) }
            Add-LiveCase `
                -Cases $cases `
                -Name "ch${channel}/output-off-before" `
                -Status $(if ($beforeReasons.Count -eq 0) { "PASS" } else { "FAIL" }) `
                -FailureReasons @($beforeReasons) `
                -Process $(if ($null -ne $beforeInvocation) { $beforeInvocation.Process } else { $null })
            if ($beforeReasons.Count -gt 0) { $channelFailed = $true }

            if (-not $channelFailed) {
                $configReasons = [System.Collections.ArrayList]::new()
                $configInvocation = $null
                try {
                    $configInvocation = Invoke-WavegenJson `
                        -Name "ch${channel}/sine-config" `
                        -CliArguments (@(
                            "configure-sine",
                            "--frequency-hz", "1000",
                            "--amplitude-vpp", "0.1",
                            "--offset-v", "0",
                            "--phase-deg", "0",
                            "--load", "50"
                        ) + $channelArguments) `
                        -ArtifactDirectory (Join-Path $run.Private "ch${channel}-sine-config")
                    if ($configInvocation.Process.exit_code -ne 0) { [void]$configReasons.Add("Command exited with code $($configInvocation.Process.exit_code).") }
                    elseif ($null -ne $configInvocation.ParseError) { [void]$configReasons.Add("Invalid JSON output: $($configInvocation.ParseError)") }
                    else {
                        $payload = $configInvocation.Payload
                        if ($payload.success -ne $true -or $payload.action -cne "configure-sine") { [void]$configReasons.Add("Sine configuration did not succeed.") }
                        if ([string]$payload.model -cne $targetCapabilityModel) { [void]$configReasons.Add("Detected model changed.") }
                        if ([int]$payload.channel -ne $channel -or [string]$payload.output_state -cne "off") { [void]$configReasons.Add("Configuration did not leave the selected channel off.") }
                        if (-not (Test-CloseNumber -Actual ([double]$payload.frequency_hz) -Expected 1000.0)) { [void]$configReasons.Add("Configured frequency was unexpected.") }
                        if (-not (Test-CloseNumber -Actual ([double]$payload.amplitude_vpp) -Expected 0.1)) { [void]$configReasons.Add("Configured amplitude was unexpected.") }
                        if (-not (Test-CloseNumber -Actual ([double]$payload.offset_v) -Expected 0.0)) { [void]$configReasons.Add("Configured offset was unexpected.") }
                        if (-not (Test-CloseNumber -Actual ([double]$payload.phase_deg) -Expected 0.0)) { [void]$configReasons.Add("Configured phase was unexpected.") }
                        if ([string]$payload.load -cne "50") { [void]$configReasons.Add("Configured load was unexpected.") }
                    }
                } catch { [void]$configReasons.Add($_.Exception.Message) }
                Add-LiveCase `
                    -Cases $cases `
                    -Name "ch${channel}/sine-config" `
                    -Status $(if ($configReasons.Count -eq 0) { "PASS" } else { "FAIL" }) `
                    -FailureReasons @($configReasons) `
                    -Process $(if ($null -ne $configInvocation) { $configInvocation.Process } else { $null })
                if ($configReasons.Count -gt 0) { $channelFailed = $true }
            } else {
                Add-LiveCase -Cases $cases -Name "ch${channel}/sine-config" -Status "N/A" -FailureReasons "Output-off-before did not pass."
            }

            if (-not $channelFailed) {
                $readbackReasons = [System.Collections.ArrayList]::new()
                $readbackInvocation = $null
                try {
                    $readbackInvocation = Invoke-WavegenJson `
                        -Name "ch${channel}/sine-readback" `
                        -CliArguments (@("status") + $channelArguments) `
                        -ArtifactDirectory (Join-Path $run.Private "ch${channel}-sine-readback")
                    if ($readbackInvocation.Process.exit_code -ne 0) { [void]$readbackReasons.Add("Command exited with code $($readbackInvocation.Process.exit_code).") }
                    elseif ($null -ne $readbackInvocation.ParseError) { [void]$readbackReasons.Add("Invalid JSON output: $($readbackInvocation.ParseError)") }
                    else {
                        $payload = $readbackInvocation.Payload
                        if ($payload.success -ne $true -or $payload.action -cne "status") { [void]$readbackReasons.Add("Status command did not succeed.") }
                        if ([string]$payload.model -cne $targetCapabilityModel) { [void]$readbackReasons.Add("Detected model changed.") }
                        if ([int]$payload.channel -ne $channel) { [void]$readbackReasons.Add("Status channel did not match.") }
                        if ([string]$payload.output_state -cne "off") { [void]$readbackReasons.Add("Status did not report output off.") }
                        if ([string]$payload.function -cne "SIN") { [void]$readbackReasons.Add("Status did not report sine.") }
                        if (-not (Test-CloseNumber -Actual ([double]$payload.frequency_hz) -Expected 1000.0 -AbsoluteTolerance 0.001 -RelativeTolerance 0.000001)) { [void]$readbackReasons.Add("Frequency readback was outside tolerance.") }
                        if (-not (Test-CloseNumber -Actual ([double]$payload.amplitude) -Expected 0.1 -AbsoluteTolerance 0.000001 -RelativeTolerance 0.0001)) { [void]$readbackReasons.Add("Amplitude readback was outside tolerance.") }
                        if ([string]$payload.amplitude_unit -cne "VPP") { [void]$readbackReasons.Add("Amplitude unit was not VPP.") }
                        if (-not (Test-CloseNumber -Actual ([double]$payload.offset_v) -Expected 0.0 -AbsoluteTolerance 0.000001)) { [void]$readbackReasons.Add("Offset readback was outside tolerance.") }
                        if ([string]$payload.load -cne "50") { [void]$readbackReasons.Add("Load readback did not match 50 ohm.") }
                    }
                } catch { [void]$readbackReasons.Add($_.Exception.Message) }
                Add-LiveCase `
                    -Cases $cases `
                    -Name "ch${channel}/sine-readback" `
                    -Status $(if ($readbackReasons.Count -eq 0) { "PASS" } else { "FAIL" }) `
                    -FailureReasons @($readbackReasons) `
                    -Process $(if ($null -ne $readbackInvocation) { $readbackInvocation.Process } else { $null })
                if ($readbackReasons.Count -gt 0) { $channelFailed = $true }
            } else {
                Add-LiveCase -Cases $cases -Name "ch${channel}/sine-readback" -Status "N/A" -FailureReasons "Sine configuration did not pass."
            }

            $afterReasons = [System.Collections.ArrayList]::new()
            $afterInvocation = $null
            try {
                $afterInvocation = Invoke-WavegenJson `
                    -Name "ch${channel}/output-off-after" `
                    -CliArguments (@("output", "--state", "off") + $channelArguments) `
                    -ArtifactDirectory (Join-Path $run.Private "ch${channel}-output-off-after")
                if ($afterInvocation.Process.exit_code -ne 0) { [void]$afterReasons.Add("Command exited with code $($afterInvocation.Process.exit_code).") }
                elseif ($null -ne $afterInvocation.ParseError) { [void]$afterReasons.Add("Invalid JSON output: $($afterInvocation.ParseError)") }
                else {
                    $payload = $afterInvocation.Payload
                    if ($payload.success -ne $true -or $payload.action -cne "output") { [void]$afterReasons.Add("Final output-off command did not succeed.") }
                    if ([int]$payload.channel -ne $channel -or [string]$payload.output_state -cne "off") { [void]$afterReasons.Add("Selected channel was not confirmed off.") }
                }
            } catch { [void]$afterReasons.Add($_.Exception.Message) }
            Add-LiveCase `
                -Cases $cases `
                -Name "ch${channel}/output-off-after" `
                -Status $(if ($afterReasons.Count -eq 0) { "PASS" } else { "FAIL" }) `
                -FailureReasons @($afterReasons) `
                -Process $(if ($null -ne $afterInvocation) { $afterInvocation.Process } else { $null })
            if ($afterReasons.Count -gt 0) { $channelFailed = $true }

            if ($channelFailed) {
                foreach ($cleanupChannel in @($channelsTested)) {
                    $cleanupReasons = [System.Collections.ArrayList]::new()
                    $cleanupInvocation = $null
                    try {
                        $cleanupInvocation = Invoke-WavegenJson `
                            -Name "ch${cleanupChannel}/cleanup-output-off" `
                            -CliArguments (@(
                                "output", "--state", "off", "--channel", [string]$cleanupChannel
                            ) + $liveCommon) `
                            -ArtifactDirectory (Join-Path $run.Private "ch${cleanupChannel}-cleanup-output-off")
                        if ($cleanupInvocation.Process.exit_code -ne 0) { [void]$cleanupReasons.Add("Cleanup exited with code $($cleanupInvocation.Process.exit_code).") }
                        elseif ($null -ne $cleanupInvocation.ParseError) { [void]$cleanupReasons.Add("Invalid cleanup JSON output: $($cleanupInvocation.ParseError)") }
                        elseif (
                            $cleanupInvocation.Payload.success -ne $true -or
                            $cleanupInvocation.Payload.action -cne "output" -or
                            [int]$cleanupInvocation.Payload.channel -ne $cleanupChannel -or
                            [string]$cleanupInvocation.Payload.output_state -cne "off"
                        ) { [void]$cleanupReasons.Add("Cleanup did not confirm the selected channel off.") }
                    } catch {
                        [void]$cleanupReasons.Add("Output OFF was not confirmed for CH${cleanupChannel}. $($_.Exception.Message)")
                    }
                    Add-LiveCase `
                        -Cases $cases `
                        -Name "ch${cleanupChannel}/cleanup-output-off" `
                        -Status $(if ($cleanupReasons.Count -eq 0) { "PASS" } else { "FAIL" }) `
                        -FailureReasons @($cleanupReasons) `
                        -Process $(if ($null -ne $cleanupInvocation) { $cleanupInvocation.Process } else { $null })
                }
                $remainingChannels = @($channels | Where-Object { $_ -gt $channel })
                if ($remainingChannels.Count -gt 0) {
                    Add-RemainingChannelCases `
                        -Cases $cases `
                        -Channels $remainingChannels `
                        -Reason "A prior channel failed; unexercised channels were skipped."
                }
                break
            }
        }
    }

    $finalReasons = [System.Collections.ArrayList]::new()
    $finalInvocation = $null
    try {
        $finalInvocation = Invoke-WavegenJson `
            -Name "final-error-queue" `
            -CliArguments (@("read-errors") + $liveCommon) `
            -ArtifactDirectory (Join-Path $run.Private "final-error-queue") -VisaLibrary $fullVisaLibrary
        if ($finalInvocation.Process.exit_code -ne 0) { [void]$finalReasons.Add("Command exited with code $($finalInvocation.Process.exit_code).") }
        elseif ($null -ne $finalInvocation.ParseError) { [void]$finalReasons.Add("Invalid JSON output: $($finalInvocation.ParseError)") }
        else {
            $payload = $finalInvocation.Payload
            if ($payload.success -ne $true -or $payload.action -cne "read-errors") { [void]$finalReasons.Add("Final error queue command did not succeed.") }
            if ([string]$payload.model -cne $targetCapabilityModel) { [void]$finalReasons.Add("Detected model changed during final diagnostics.") }
            if ($payload.empty_confirmed -ne $true -or $payload.limit_reached -ne $false) { [void]$finalReasons.Add("Final error queue was not confirmed empty.") }
            if ($payload.has_errors -ne $false) { [void]$finalReasons.Add("Validation left instrument errors in the final queue result.") }
        }
    } catch { [void]$finalReasons.Add($_.Exception.Message) }
    Add-LiveCase `
        -Cases $cases `
        -Name "final-error-queue" `
        -Status $(if ($finalReasons.Count -eq 0) { "PASS" } else { "FAIL" }) `
        -FailureReasons @($finalReasons) `
        -Process $(if ($null -ne $finalInvocation) { $finalInvocation.Process } else { $null })
}

$report.channels_tested = @($channelsTested)
$report.cases = @($cases)
$report.summary_counts = Get-SummaryCounts -Cases $cases
$report.status = if ($Suite -eq 'full') {
    if (Test-FullValidationPass -Cases @($cases) -RequiredNames $plannedCases) { 'PASS' } else { 'FAIL' }
} elseif ($report.summary_counts.failed -eq 0) { 'PASS' } else { 'FAIL' }
$published = Publish-LiveArtifacts `
    -Report $report `
    -Run $run `
    -ExtraSensitiveValues $detectedSensitiveValues
if (-not $published) {
    $report.status = "FAIL"
}

Write-CompletionSummary `
    -Result $report.status `
    -Run $run `
    -ShareableAvailable $published
if ($report.status -eq "PASS") {
    exit 0
}
exit 1
