Set-StrictMode -Version Latest

$script:ValidationTargetProfiles = @(
    [pscustomobject]@{ model_id = "keysight-33510b"; model = "33510B" },
    [pscustomobject]@{ model_id = "keysight-33512b"; model = "33512B" },
    [pscustomobject]@{ model_id = "keysight-33521b"; model = "33521B" }
)

function Resolve-ValidationTargets {
    param([AllowNull()][AllowEmptyString()][string]$Target = "all")

    $profiles = @($script:ValidationTargetProfiles)
    $seen = @{}
    foreach ($profile in $profiles) {
        $modelId = [string]$profile.model_id
        if (
            [string]::IsNullOrWhiteSpace($modelId) -or
            $modelId -cne $modelId.ToLowerInvariant() -or
            [string]::IsNullOrWhiteSpace([string]$profile.model) -or
            $seen.ContainsKey($modelId)
        ) {
            throw "Invalid validation target profile '$modelId'."
        }
        $seen[$modelId] = $true
    }

    if ([string]::IsNullOrWhiteSpace($Target)) {
        throw "Missing target. Use 'all' or one of: $(@($seen.Keys) -join ', ')."
    }
    $normalized = $Target.Trim().ToLowerInvariant()
    if ($normalized -eq "all") {
        return $profiles
    }
    $matches = @($profiles | Where-Object { $_.model_id -eq $normalized })
    if ($matches.Count -ne 1) {
        throw "Unsupported target '$Target'. Use 'all' or one of: $(@($seen.Keys) -join ', ')."
    }
    return $matches[0]
}

function Resolve-ValidationTarget {
    param([AllowNull()][AllowEmptyString()][string]$Target)

    $targets = @(Resolve-ValidationTargets -Target $Target)
    if ($targets.Count -ne 1) {
        throw "A single canonical target is required."
    }
    return $targets[0]
}

function Get-FullPath {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [string]$BaseRoot
    )

    if ([System.IO.Path]::IsPathRooted($Path) -or [string]::IsNullOrWhiteSpace($BaseRoot)) {
        return [System.IO.Path]::GetFullPath($Path)
    }
    return [System.IO.Path]::GetFullPath((Join-Path $BaseRoot $Path))
}

function Assert-PathUnderRoot {
    param(
        [Parameter(Mandatory = $true)][string]$RootPath,
        [Parameter(Mandatory = $true)][string]$Path,
        [string]$Message = "Path is outside the allowed root: '{0}'."
    )

    $rootFull = (Get-FullPath -Path $RootPath).TrimEnd('\', '/')
    $pathFull = Get-FullPath -Path $Path
    $comparison = [System.StringComparison]::OrdinalIgnoreCase
    if ($pathFull.Equals($rootFull, $comparison)) {
        return
    }
    $prefix = $rootFull + [System.IO.Path]::DirectorySeparatorChar
    if (-not $pathFull.StartsWith($prefix, $comparison)) {
        throw ($Message -f $pathFull)
    }
}

function Get-PackageVersion {
    param([Parameter(Mandatory = $true)][string]$ProjectRoot)

    $pyproject = Join-Path $ProjectRoot "pyproject.toml"
    $match = Select-String -LiteralPath $pyproject -Pattern '^version\s*=\s*"([^"]+)"' |
        Select-Object -First 1
    if ($null -eq $match) {
        return $null
    }
    return $match.Matches[0].Groups[1].Value
}

function Get-GitHead {
    param([Parameter(Mandatory = $true)][string]$ProjectRoot)

    try {
        $head = & git -C $ProjectRoot rev-parse HEAD 2>$null
        if ($LASTEXITCODE -eq 0) {
            return $head.Trim()
        }
    } catch {
    }
    return $null
}

function Assert-FullGitRevision {
    param(
        [Parameter(Mandatory = $true)][string]$ProjectRoot,
        [string]$ExpectedHead
    )

    $head = Get-GitHead -ProjectRoot $ProjectRoot
    if ([string]::IsNullOrWhiteSpace($head)) {
        throw 'Full requires a readable Git HEAD.'
    }
    try {
        $status = @(& git -C $ProjectRoot status --porcelain 2>$null)
        if ($LASTEXITCODE -ne 0) { throw 'Git status failed.' }
    } catch {
        throw 'Full requires a successful Git working-tree status check.'
    }
    if ($status.Count -ne 0) {
        throw 'Full requires a clean Git working tree.'
    }
    if ($ExpectedHead -and $head -cne $ExpectedHead) {
        throw 'Full requires the Git HEAD to remain unchanged during validation.'
    }
    return $head
}

function Write-Utf8NoBomText {
    param(
        [Parameter(Mandatory = $true)][string]$LiteralPath,
        [Parameter(Mandatory = $true)][AllowEmptyString()][string]$Text
    )

    [System.IO.File]::WriteAllText(
        $LiteralPath,
        $Text,
        [System.Text.UTF8Encoding]::new($false)
    )
}

function Write-Utf8NoBomLines {
    param(
        [Parameter(Mandatory = $true)][string]$LiteralPath,
        [Parameter(Mandatory = $true)][AllowEmptyCollection()][AllowEmptyString()][string[]]$Lines
    )

    [System.IO.File]::WriteAllLines(
        $LiteralPath,
        $Lines,
        [System.Text.UTF8Encoding]::new($false)
    )
}

function Write-JsonReport {
    param(
        [Parameter(Mandatory = $true)][string]$LiteralPath,
        [Parameter(Mandatory = $true)]$Report,
        [int]$Depth = 20
    )

    Write-Utf8NoBomText -LiteralPath $LiteralPath -Text ($Report | ConvertTo-Json -Depth $Depth)
}

function New-SafeCaseName {
    param([Parameter(Mandatory = $true)][string]$Name)

    return ($Name -replace '[^A-Za-z0-9_.-]', '_')
}

function Write-CaseStatus {
    param(
        [Parameter(Mandatory = $true)][ValidateSet("PASS", "FAIL", "N/A")][string]$Status,
        [Parameter(Mandatory = $true)][string]$Name,
        [string]$Context = "",
        [AllowEmptyCollection()][string[]]$FailureReasons = @()
    )

    $prefix = if ([string]::IsNullOrWhiteSpace($Context)) { "" } else { "${Context} " }
    Write-Host ("{0,-5} {1}{2}" -f $Status, $prefix, $Name)
    foreach ($reason in @($FailureReasons)) {
        Write-Host "      failure reason: ${reason}"
    }
}

function ConvertTo-ProcessArgument {
    param([Parameter(Mandatory = $true)][AllowEmptyString()][string]$Argument)

    if ($Argument -notmatch '[\s"]' -and $Argument.Length -gt 0) {
        return $Argument
    }
    $builder = [System.Text.StringBuilder]::new()
    [void]$builder.Append('"')
    $backslashes = 0
    foreach ($char in $Argument.ToCharArray()) {
        if ($char -eq '\') {
            $backslashes += 1
            continue
        }
        if ($char -eq '"') {
            [void]$builder.Append(('\' * ($backslashes * 2 + 1)))
            [void]$builder.Append('"')
            $backslashes = 0
            continue
        }
        if ($backslashes -gt 0) {
            [void]$builder.Append(('\' * $backslashes))
            $backslashes = 0
        }
        [void]$builder.Append($char)
    }
    if ($backslashes -gt 0) {
        [void]$builder.Append(('\' * ($backslashes * 2)))
    }
    [void]$builder.Append('"')
    return $builder.ToString()
}

function Join-ProcessArguments {
    param([Parameter(Mandatory = $true)][string[]]$Arguments)

    return (($Arguments | ForEach-Object { ConvertTo-ProcessArgument -Argument $_ }) -join " ")
}

function Stop-CapturedProcess {
    param([System.Diagnostics.Process]$Process, [switch]$KillProcessTree)

    $treeStopped = -not $KillProcessTree
    if ($KillProcessTree) {
        try {
            if ($env:OS -eq 'Windows_NT') {
                # Windows PowerShell lacks Process.Kill(entireProcessTree).
                $stopInfo = [System.Diagnostics.ProcessStartInfo]::new()
                $stopInfo.FileName = Join-Path ([Environment]::SystemDirectory) 'taskkill.exe'
                $stopInfo.Arguments = "/PID $($Process.Id) /T /F"
                $stopInfo.UseShellExecute = $false
                $stopInfo.CreateNoWindow = $true
                $stopInfo.RedirectStandardOutput = $true
                $stopInfo.RedirectStandardError = $true
                $stopper = [System.Diagnostics.Process]::Start($stopInfo)
                try {
                    $stopper.BeginOutputReadLine()
                    $stopper.BeginErrorReadLine()
                    if ($stopper.WaitForExit(5000)) { $treeStopped = $stopper.ExitCode -eq 0 }
                } finally {
                    try { if (-not $stopper.HasExited) { $stopper.Kill() } }
                    finally { $stopper.Dispose() }
                }
            } else {
                $Process.Kill($true)
                $treeStopped = $true
            }
        } catch { $treeStopped = $false }
    }

    # Attempt to stop the direct child even when tree termination fails.
    try { if (-not $Process.HasExited) { $Process.Kill() } } catch { }
    return ($Process.WaitForExit(1000) -and $treeStopped)
}

function Get-FullVisaLibrary {
    param([string]$Backend)

    if ($Backend -ceq '@py') { return '@py' }
    if ($Backend -cne 'system') { throw 'Unsupported Full VISA backend.' }

    # Match Core's explicit wrapper; do not retain environment library overrides.
    return '@ivi'
}

function Invoke-CapturedCommand {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [Parameter(Mandatory = $true)][string]$StdOutPath,
        [Parameter(Mandatory = $true)][string]$StdErrPath,
        [string]$WorkingDirectory = (Get-Location).Path,
        [switch]$CaptureInMemory,
        [ValidateRange(1, 3600)][int]$TimeoutSeconds = 30,
        [switch]$KillProcessTree,
        [string]$VisaLibrary = ''
    )

    $psi = [System.Diagnostics.ProcessStartInfo]::new()
    $psi.FileName = $FilePath
    $psi.WorkingDirectory = $WorkingDirectory
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.Arguments = Join-ProcessArguments -Arguments $Arguments
    if (-not [string]::IsNullOrEmpty($VisaLibrary)) {
        $psi.EnvironmentVariables['PYVISA_LIBRARY'] = $VisaLibrary
    }

    $process = [System.Diagnostics.Process]::Start($psi)
    $stopwatch = [System.Diagnostics.Stopwatch]::StartNew()
    $timeoutDetail = $null
    $terminationConfirmed = $true
    try {
        $stdoutTask = $process.StandardOutput.ReadToEndAsync()
        $stderrTask = $process.StandardError.ReadToEndAsync()
        $timeoutMs = $TimeoutSeconds * 1000
        if (-not $process.WaitForExit($timeoutMs)) {
            $timeoutDetail = 'waiting for process exit'
        } else {
            $remainingMs = [int][math]::Max(0, $timeoutMs - $stopwatch.ElapsedMilliseconds)
            $streams = [System.Threading.Tasks.Task[]]@($stdoutTask, $stderrTask)
            if (-not [System.Threading.Tasks.Task]::WaitAll($streams, $remainingMs)) {
                $timeoutDetail = 'waiting for stdout/stderr to close'
                $terminationConfirmed = $false
            } else {
                $stdout = $stdoutTask.GetAwaiter().GetResult()
                $stderr = $stderrTask.GetAwaiter().GetResult()
                $exitCode = $process.ExitCode
            }
        }
    } finally {
        try {
            if (-not $process.HasExited) {
                $terminationConfirmed = Stop-CapturedProcess -Process $process -KillProcessTree:$KillProcessTree
            }
        } catch {
            $terminationConfirmed = $false
        } finally {
            try {
                $process.StandardOutput.Dispose()
                $process.StandardError.Dispose()
            } finally {
                $process.Dispose()
            }
        }
    }
    if ($timeoutDetail) {
        $message = "$Name timed out after $TimeoutSeconds seconds $timeoutDetail."
        if (-not $terminationConfirmed) { $message += ' Subprocess termination could not be confirmed.' }
        $timeout = [TimeoutException]::new($message)
        $timeout.Data['TerminationUnconfirmed'] = -not $terminationConfirmed
        throw $timeout
    }
    $stopwatch.Stop()

    $result = [ordered]@{
        name = $Name
        exit_code = $exitCode
        duration_ms = [math]::Round($stopwatch.Elapsed.TotalMilliseconds, 3)
        success = ($exitCode -eq 0)
    }
    if ($CaptureInMemory) {
        $result.stdout_text = $stdout
        $result.stderr_text = $stderr
    } else {
        foreach ($directory in @((Split-Path -Parent $StdOutPath), (Split-Path -Parent $StdErrPath))) {
            if ($directory) { New-Item -ItemType Directory -Force -Path $directory | Out-Null }
        }
        Write-Utf8NoBomText -LiteralPath $StdOutPath -Text $stdout
        Write-Utf8NoBomText -LiteralPath $StdErrPath -Text $stderr
        $result.command = $FilePath
        $result.arguments = @($Arguments)
        $result.stdout = $StdOutPath
        $result.stderr = $StdErrPath
    }
    return $result
}

function Invoke-WavegenJson {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string[]]$CliArguments,
        [Parameter(Mandatory = $true)][string]$ArtifactDirectory,
        [string]$VisaLibrary = ''
    )

    $stdoutPath = Join-Path $ArtifactDirectory 'stdout.json'
    $arguments = @('-c', 'from wavegen_tool_cli.cli import main; raise SystemExit(main())') + $CliArguments
    # A bounded error drain can perform up to 20 queries with the VISA timeout.
    $timeoutSeconds = if ($CliArguments[0] -eq 'read-errors') { 120 } else { 30 }
    $process = Invoke-CapturedCommand -Name $Name -FilePath $Python -Arguments $arguments `
        -StdOutPath $stdoutPath -StdErrPath (Join-Path $ArtifactDirectory 'stderr.txt') `
        -WorkingDirectory $repoRoot -CaptureInMemory:(-not $DebugArtifacts) -TimeoutSeconds $timeoutSeconds `
        -VisaLibrary $VisaLibrary
    $raw = if ($DebugArtifacts) { [IO.File]::ReadAllText($stdoutPath) } else { $process.stdout_text }
    $process.Remove('stdout_text')
    $process.Remove('stderr_text')

    $payload = $null
    $parseError = $null
    try {
        if ([string]::IsNullOrWhiteSpace($raw)) { throw 'CLI returned empty JSON output.' }
        $payload = $raw | ConvertFrom-Json -ErrorAction Stop
    } catch {
        $parseError = 'CLI returned invalid or empty JSON.'
    }
    if ($process.exit_code -ne 0 -and $null -ne $payload -and 'error' -in $payload.PSObject.Properties.Name) {
        $process.cli_error = [string]$payload.error
    }
    return [pscustomobject]@{ Process = $process; Payload = $payload; ParseError = $parseError }
}

function New-ValidationRunDirectory {
    param(
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [Parameter(Mandatory = $true)][string]$BaseRoot,
        # Optional caller-chosen run-directory suffix. The live runner
        # passes a unique value for its embedded Preflight so the report
        # can be attributed to that run within the shared artifact root;
        # the run_*/private|shareable layout is unchanged.
        [string]$RunSuffix = ''
    )

    $repoFull = Get-FullPath -Path $RepoRoot
    $artifactRoot = Get-FullPath -Path (Join-Path $repoFull ".tmp_tests")
    $baseFull = Get-FullPath -Path $BaseRoot -BaseRoot $repoFull
    Assert-PathUnderRoot `
        -RootPath $artifactRoot `
        -Path $baseFull `
        -Message "Validation artifact path is outside .tmp_tests: '{0}'."

    # \A/\z, not ^/$: $ also matches before a trailing newline, which
    # would let a control character into the run directory name.
    if ($RunSuffix -and $RunSuffix -notmatch '\A[A-Za-z0-9]+\z') {
        throw "Run suffix must be alphanumeric: '$RunSuffix'."
    }
    New-Item -ItemType Directory -Force -Path $baseFull | Out-Null
    $suffix = if ($RunSuffix) { $RunSuffix } else { [Guid]::NewGuid().ToString("N").Substring(0, 8) }
    $root = Join-Path $baseFull ("run_" + (Get-Date -Format "yyyyMMdd_HHmmss_fff") + "_${suffix}")
    $private = Join-Path $root "private"
    $shareable = Join-Path $root "shareable"
    New-Item -ItemType Directory -Path $private, $shareable | Out-Null
    return [pscustomobject]@{
        Root = $root
        Private = $private
        Shareable = $shareable
    }
}


function Get-AdvancedOption {
    param([string[]]$Arguments, [string]$Flag)
    $index = [array]::IndexOf($Arguments, $Flag)
    if ($index -lt 0 -or $index + 1 -ge $Arguments.Count) { return $null }
    return $Arguments[$index + 1]
}

function Get-AdvancedReadbackExpectation {
    param([string[]]$Arguments)
    $settings = @{}
    $mode = $null
    $modulations = @(
        @{ flag = '--am-depth'; name = 'AM'; field = 'depth_percent'; freq = '--am-frequency' },
        @{ flag = '--fm-deviation'; name = 'FM'; field = 'deviation_hz'; freq = '--fm-frequency' },
        @{ flag = '--pm-deviation-deg'; name = 'PM'; field = 'deviation_deg'; freq = '--pm-frequency' },
        @{ flag = '--fsk-hop-frequency'; name = 'FSK'; field = 'hop_frequency_hz'; freq = '--fsk-rate' },
        @{ flag = '--bpsk-phase-shift-deg'; name = 'BPSK'; field = 'phase_shift_deg'; freq = '--bpsk-rate' },
        @{ flag = '--pwm-deviation-s'; name = 'PWM'; field = 'deviation_s'; freq = '--pwm-frequency' },
        @{ flag = '--sum-amplitude-percent'; name = 'SUM'; field = 'amplitude_percent'; freq = '--sum-frequency' }
    )
    foreach ($mod in $modulations) {
        $value = Get-AdvancedOption $Arguments $mod.flag
        if ($null -eq $value) { continue }
        $mode = $mod.name
        if ($mode -eq 'AM' -and (Get-AdvancedOption $Arguments '--am-type') -eq 'dssc') { $mode = 'AM-DSSC' }
        $settings.source = 'internal'
        $settings[$mod.field] = [double]$value
        $shape = Get-AdvancedOption $Arguments "--$($mod.name.ToLowerInvariant())-shape"
        if ($null -ne $shape) { $settings.shape = $shape }
        $freq = Get-AdvancedOption $Arguments $mod.freq
        if ($null -ne $freq) {
            $field = if ($mod.name -in @('FSK', 'BPSK')) { 'rate_hz' } else { 'internal_frequency_hz' }
            $settings[$field] = [double]$freq
        }
        break
    }
    if ($null -eq $mode -and '--gated-burst' -in $Arguments) {
        $mode = 'BURST'
        $settings.burst_mode = 'gated'
        $settings.gate_polarity = [string](Get-AdvancedOption $Arguments '--gate-polarity')
    } elseif ($null -eq $mode -and '--burst-count' -in $Arguments) {
        $mode = 'BURST'
        $settings.burst_mode = 'counted'
        $settings.count = [int](Get-AdvancedOption $Arguments '--burst-count')
        $trigger = Get-AdvancedOption $Arguments '--burst-trigger-source'
        if ($null -eq $trigger) { $trigger = 'immediate' }
        $settings.trigger_source = $trigger
        $period = Get-AdvancedOption $Arguments '--burst-period-s'
        if ($null -ne $period) { $settings.period_s = [double]$period }
        $timer = Get-AdvancedOption $Arguments '--burst-trigger-timer-s'
        if ($null -ne $timer) { $settings.trigger_timer_s = [double]$timer }
        $slope = Get-AdvancedOption $Arguments '--burst-trigger-slope'
        if ($null -ne $slope) { $settings.trigger_slope = $slope }
        $delay = Get-AdvancedOption $Arguments '--burst-trigger-delay-s'
        if ($null -ne $delay) { $settings.trigger_delay_s = [double]$delay }
    } elseif ($null -eq $mode -and $Arguments[0] -like '*-list-sweep') {
        $mode = 'LIST'
        $frequencies = Get-AdvancedOption $Arguments '--frequencies-hz'
        $settings.frequencies_hz = @($frequencies.Split(',') | ForEach-Object { [double]$_ })
        $dwell = Get-AdvancedOption $Arguments '--dwell-s'
        if ($null -ne $dwell) { $settings.dwell_s = [double]$dwell }
        $trigger = Get-AdvancedOption $Arguments '--trigger-source'
        $settings.trigger_source = if ($null -ne $trigger) { $trigger } else { 'immediate' }
    } elseif ($null -eq $mode -and $Arguments[0] -like '*-sweep') {
        $mode = 'SWEEP'
        $settings.spacing = [string](Get-AdvancedOption $Arguments '--spacing')
        $settings.start_frequency_hz = [double](Get-AdvancedOption $Arguments '--start-frequency-hz')
        $settings.stop_frequency_hz = [double](Get-AdvancedOption $Arguments '--stop-frequency-hz')
        $settings.sweep_time_s = [double](Get-AdvancedOption $Arguments '--sweep-time-s')
        $trigger = Get-AdvancedOption $Arguments '--trigger-source'
        $settings.trigger_source = if ($null -ne $trigger) { $trigger } else { 'immediate' }
        foreach ($pair in @(@('--hold-time-s', 'hold_time_s'), @('--return-time-s', 'return_time_s'), @('--trigger-timer-s', 'trigger_timer_s'), @('--trigger-delay-s', 'trigger_delay_s'))) {
            $value = Get-AdvancedOption $Arguments $pair[0]
            if ($null -ne $value) { $settings[$pair[1]] = [double]$value }
        }
        if ($settings.trigger_source -eq 'external') {
            $slope = Get-AdvancedOption $Arguments '--trigger-slope'
            $settings.trigger_slope = if ($null -ne $slope) { $slope } else { 'positive' }
        }
    }
    if ($mode -eq 'BURST') {
        $settings.phase_deg = [double](Get-AdvancedOption $Arguments '--burst-start-phase-deg')
    }
    if ($null -eq $mode) { $mode = 'CW' }
    return [pscustomobject]@{ advanced_mode = $mode; settings = $settings }
}


$script:FullValidationModes = @('static', 'modulation', 'burst', 'sweep', 'list-sweep', 'output', 'arbitrary', 'sequence', 'software-sequence', 'basic-workflows', 'dual-channel')

function Resolve-SelectedValidationModes {
    param(
        [string]$Suite, [string[]]$Modes = @(), [bool]$Specified = $false
    )

    if ($Specified -and $Suite -ne 'full') {
        throw '-Modes requires -Suite full; Smoke does not support mode selection.'
    }
    $selected = @($script:FullValidationModes)
    if ($Specified) {
        $requested = @($Modes | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim().ToLowerInvariant() })
        if ($requested.Count -eq 0 -or @($requested | Where-Object { -not $_ -or $_ -notin $script:FullValidationModes }).Count -gt 0) {
            throw "Modes must contain one or more of: $($script:FullValidationModes -join ', ')."
        }
        $selected = @($script:FullValidationModes | Where-Object { $_ -in $requested })
    }
    return $selected
}

function Get-ApplicableValidationModes {
    param(
        [Parameter(Mandatory = $true)][string[]]$Modes,
        [Parameter(Mandatory = $true)]$Capabilities,
        [bool]$RejectUnsupportedArbitrary = $false,
        [string]$ModelId = ''
    )
    $modelLabel = if ([string]::IsNullOrWhiteSpace($ModelId)) { 'The selected model' }
        else { "The selected model $ModelId" }
    $supportsArbitrary = $null -ne $Capabilities.max_arbitrary_sample_rate_hz
    $unsupportedArbitrary = @($Modes | Where-Object { $_ -in @('arbitrary', 'sequence') })
    if (-not $supportsArbitrary -and $RejectUnsupportedArbitrary -and
        $unsupportedArbitrary.Count -gt 0) {
        $label = if ($unsupportedArbitrary.Count -eq 2) { 'Arbitrary or Sequence' }
            elseif ($unsupportedArbitrary[0] -eq 'arbitrary') { 'Arbitrary' } else { 'Sequence' }
        throw "$modelLabel does not support $label validation."
    }
    $supportsDual = $Capabilities.channel_count -eq 2
    if (-not $supportsDual -and $RejectUnsupportedArbitrary -and 'dual-channel' -in $Modes) {
        throw "$modelLabel does not support dual-channel validation."
    }
    return @($Modes | Where-Object { ($supportsArbitrary -or $_ -notin @('arbitrary', 'sequence')) -and ($supportsDual -or $_ -ne 'dual-channel') })
}

function New-ArbitraryValidationFixtures {
    param([Parameter(Mandatory = $true)][string]$Directory)

    [void][IO.Directory]::CreateDirectory($Directory)
    $token = [guid]::NewGuid().ToString('N').Substring(0, 7).ToUpperInvariant()
    $names = @{}
    foreach ($key in @('A', 'B', 'C', 'D', 'E', 'F', 'G', 'H')) { $names[$key] = "WG${key}_$token" }
    $csv = Join-Path $Directory 'wave.csv'
    Write-Utf8NoBomText -LiteralPath $csv -Text ("0`n0.25`n0.5`n0.25`n0`n-0.25`n-0.5`n-0.25`n0`n0.25`n0.5`n0.25`n0`n-0.25`n-0.5`n-0.25`n")
    $idleCsv = Join-Path $Directory 'idle.csv'
    Write-Utf8NoBomText -LiteralPath $idleCsv -Text ("0`n" * 16)
    $bus = Join-Path $Directory 'sequence-bus.json'
    $external = Join-Path $Directory 'sequence-external.json'
    $externalNegative = Join-Path $Directory 'sequence-external-negative.json'
    $busFunctional = Join-Path $Directory 'sequence-bus-functional.json'
    $common = @{ version = 1; sample_rate_hz = 1000000; amplitude_vpp = 0.1; offset_v = 0; load = '50' }
    $busDocument = $common.Clone()
    $busDocument.name = "WGSB_$token"
    $busDocument.trigger_source = 'bus'
    $busDocument.steps = @(
        @{ waveform = $names.B; play_control = 'once' },
        @{ waveform = $names.C; play_control = 'repeat'; repeat_count = 2 },
        @{ waveform = $names.B; play_control = 'onceWaitTrig' },
        @{ waveform = $names.C; play_control = 'repeatTilTrig' }
    )
    $busFunctionalDocument = $common.Clone()
    $busFunctionalDocument.name = "WGSO_$token"
    $busFunctionalDocument.sample_rate_hz = 1600
    $busFunctionalDocument.trigger_source = 'bus'
    $busFunctionalDocument.steps = @(
        @{ waveform = $names.G; play_control = 'onceWaitTrig' },
        @{ waveform = $names.F; play_control = 'repeat'; repeat_count = 200 }
    )
    Write-Utf8NoBomText -LiteralPath $busFunctional -Text ($busFunctionalDocument | ConvertTo-Json -Depth 6 -Compress)
    $externalDocument = $common.Clone()
    $externalDocument.name = "WGSE_$token"
    $externalDocument.trigger_source = 'external'
    $externalDocument.trigger_slope = 'positive'
    $externalDocument.sample_rate_hz = 1600
    $externalDocument.steps = @(
        @{ waveform = $names.H; play_control = 'onceWaitTrig' },
        @{ waveform = $names.D; play_control = 'repeat'; repeat_count = 200 }
    )
    Write-Utf8NoBomText -LiteralPath $bus -Text ($busDocument | ConvertTo-Json -Depth 6 -Compress)
    Write-Utf8NoBomText -LiteralPath $external -Text ($externalDocument | ConvertTo-Json -Depth 6 -Compress)
    $externalDocument.trigger_slope = 'negative'
    Write-Utf8NoBomText -LiteralPath $externalNegative -Text ($externalDocument | ConvertTo-Json -Depth 6 -Compress)
    return [pscustomobject]@{
        csv = $csv; idleCsv = $idleCsv; bus = $bus; busFunctional = $busFunctional; external = $external
        externalNegative = $externalNegative
        nameA = $names.A; nameB = $names.B; nameC = $names.C; nameD = $names.D; nameE = $names.E; nameF = $names.F
        nameG = $names.G; nameH = $names.H
        softwareWave = "WGW_$token"; softwareNative = "WGN_$token"
    }
}

function Test-ValidationCommandUsesChannel {
    param([string]$Command)
    return $Command -notin @('trigger', 'configure-sync', 'sync-output', 'readback-sync', 'run-software-sequence', 'phase-sync')
}

function Get-SoftwareSequenceIntent {
    param($Document)
    $steps = @($Document.steps)
    return [ordered]@{
        actions = @($steps | ForEach-Object { $_.action })
        step_checks = @(for ($i = 0; $i -lt $steps.Count; $i++) {
            $step = $steps[$i]
            if ($step.action -ceq 'output' -and $step.arguments.channel -cne 'all') {
                $state = if ($step.arguments.enabled) { 'on' } else { 'off' }
                @{ index = $i; field = 'output_state'; value = $state }
            } elseif ($step.action -ceq 'wait') {
                @{ index = $i; field = 'seconds'; value = [double]$step.arguments.seconds }
            }
        })
        output_on = @($steps | Where-Object { $_.action -ceq 'output' -and $_.arguments.enabled -eq $true }).Count -gt 0
        upload_count = @($steps | Where-Object action -CEQ 'upload-arbitrary').Count
        wait_seconds = [double](($steps | Where-Object action -CEQ 'wait' | ForEach-Object { $_.arguments.seconds } | Measure-Object -Sum).Sum)
    }
}

function Assert-SoftwareSequenceResult {
    param($Payload, $Intent, [int]$Channel, [switch]$DryRun)
    $expectedChannels = if ($Intent -is [System.Collections.IDictionary] -and $Intent.Contains('channels')) { @($Intent.channels) -join ',' } else { [string]$Channel }
    $count = @($Intent.actions).Count
    if ($Payload.step_count -ne $count -or $Payload.loop_count -ne 1 -or
        $Payload.execution_units -ne $count -or $Payload.total_wait_seconds -ne $Intent.wait_seconds -or
        (@($Payload.channels) -join ',') -cne $expectedChannels) {
        throw 'Software sequence did not report the expected steps, wait or channel.'
    }
    if ($DryRun) {
        if ($Payload.executed -ne $false -or $Payload.status -cne 'planned' -or
            $Payload.completed_step_executions -ne 0 -or $null -ne $Payload.cleanup -or
            (@($Payload.steps.action) -join ',') -cne ($Intent.actions -join ',')) {
            throw 'Invalid hardware-free software sequence plan.'
        }
        return
    }
    $expectedCleanupChannel = if ($Intent.output_on) { $expectedChannels } else { '' }
    if ($Payload.executed -ne $true -or $Payload.status -cne 'completed' -or
        $Payload.completed_loops -ne 1 -or $Payload.completed_step_executions -ne $count -or
        (@($Payload.results.action) -join ',') -cne ($Intent.actions -join ',') -or
        $null -eq $Payload.cleanup -or @($Payload.cleanup.errors).Count -ne 0 -or
        (@($Payload.cleanup.attempted_channels) -join ',') -cne $expectedCleanupChannel -or
        (@($Payload.cleanup.confirmed_off_channels) -join ',') -cne $expectedCleanupChannel) {
        throw 'Software sequence did not complete in order with confirmed safe cleanup.'
    }
    if ($Intent.Contains('step_checks')) {
        foreach ($check in $Intent.step_checks) {
            $result = $Payload.results[$check.index]
            $property = $result.PSObject.Properties[$check.field]
            if ($null -eq $property -or $null -eq $property.Value -or $property.Value -cne $check.value) {
                throw "Software sequence step $($check.index + 1) returned unexpected $($check.field)."
            }
        }
    }
    if ($Intent.Contains('joint_checks')) {
        foreach ($check in $Intent.joint_checks) {
            $actual = $Payload.results[$check.index]
            foreach ($field in $check.path) {
                if ($null -eq $actual -or $null -eq $actual.PSObject.Properties[$field]) {
                    throw "Missing joint sequence readback: $($check.path -join '.')."
                }
                $actual = $actual.PSObject.Properties[$field].Value
            }
            if ($check.value -is [double] -or $check.value -is [int]) {
                if ($null -eq $actual -or [Math]::Abs([double]$actual - [double]$check.value) -gt 0.00000001) {
                    throw "Joint sequence numeric readback mismatch: $($check.path -join '.')."
                }
            } elseif ($null -eq $actual -or $actual -cne $check.value) {
                throw "Joint sequence readback mismatch: $($check.path -join '.')."
            }
        }
    }
    if ($Intent.upload_count -gt 0) {
        $upload = $Payload.results[0]
        $native = $Payload.results[2]
        $catalog = $Payload.results[3]
        $catalogNames = @($catalog.names | ForEach-Object { ($_ -split '[:/\\]')[-1] -replace '\.(arb|barb|seq)$' })
        if ($upload.sample_count -ne 16 -or $native.step_count -ne 1 -or
            $upload.name -notin $catalogNames -or $native.name -notin $catalogNames) {
            throw 'Software sequence upload and native sequence were not confirmed in the Arbitrary catalog.'
        }
    }
}

function Get-BasicWorkflowValidationRecipes {
    param([int]$Channel, [string]$FixtureDirectory)

    $sine = @{ action = 'configure-sine'; arguments = @{ frequency_hz = 1000; amplitude_vpp = 0.1 } }
    $square = @{ action = 'configure-square'; arguments = @{ frequency_hz = 2000; amplitude_vpp = 0.1 } }
    $sineFile = 'timed-output.json'
    $waveformsFile = 'waveform-sequence.json'
    if ($FixtureDirectory) {
        [void][IO.Directory]::CreateDirectory($FixtureDirectory)
        $sineFile = Join-Path $FixtureDirectory $sineFile
        $waveformsFile = Join-Path $FixtureDirectory $waveformsFile
        Write-Utf8NoBomText -LiteralPath $sineFile -Text (ConvertTo-Json -InputObject $sine -Depth 10 -Compress)
        $waveforms = @(@{ waveform = $sine; duration_s = 1 }, @{ waveform = $square; duration_s = 1 })
        Write-Utf8NoBomText -LiteralPath $waveformsFile -Text (ConvertTo-Json -InputObject $waveforms -Depth 10 -Compress)
    }

    function New-BasicRecipe {
        param($Name, $Arguments, $Actions, $Wait, $Readback, [switch]$AllowOutputOn,
            [int]$Loops = 1, $Values = @{}, [double[]]$Waits = @())
        [pscustomobject]@{
            name = "ch$Channel/$Name"; family = 'basic-workflows'; channel = $Channel
            required = $true; observation = $null; allow_output_on = [bool]$AllowOutputOn
            steps = @([pscustomobject]@{
                arguments = @($Arguments); readback = $Readback; result = @{}
                workflow_intent = @{
                    actions = @($Actions); wait_seconds = $Wait; waits = $Waits; loop_count = $Loops
                    output_on = 'output' -in $Actions -or 'run-sine-list-sweep-once' -in $Actions; values = $Values
                }
            })
        }
    }

    New-BasicRecipe 'timed-output' @('run-timed-output', '--file', $sineFile, '--duration-s', '2') `
        @('configure-sine', 'output', 'wait', 'output') 2 @{ function = 'SIN'; frequency_hz = 1000; amplitude = 0.1 } -AllowOutputOn -Waits @(2)
    New-BasicRecipe 'amplitude-ramp' @('run-amplitude-ramp', '--start-vpp', '0.1', '--stop-vpp', '0.25', '--step-vpp', '0.1', '--dwell-s', '1') `
        @('configure-sine', 'output', 'wait', 'update-sine-amplitude', 'wait', 'update-sine-amplitude', 'wait', 'output') 3 `
        @{ function = 'SIN'; amplitude = 0.25 } -AllowOutputOn -Waits @(1, 1, 1) `
        -Values @{ ramp_points = @(0.1, 0.2, 0.25) }
    New-BasicRecipe 'amplitude-ramp-descending' @('run-amplitude-ramp', '--start-vpp', '0.25', '--stop-vpp', '0.1', '--step-vpp', '0.1', '--dwell-s', '1') `
        @('configure-sine', 'output', 'wait', 'update-sine-amplitude', 'wait', 'update-sine-amplitude', 'wait', 'output') 3 `
        @{ function = 'SIN'; amplitude = 0.1 } -AllowOutputOn -Waits @(1, 1, 1) `
        -Values @{ ramp_points = @(0.25, 0.15, 0.1) }
    New-BasicRecipe 'output-cycle' @('run-output-cycle', '--on-s', '1', '--off-s', '1', '--cycles', '2') `
        @('output', 'wait', 'output', 'wait') 4 @{} -AllowOutputOn -Loops 2 -Waits @(1, 1)
    New-BasicRecipe 'waveform-sequence' @('run-waveform-sequence', '--file', $waveformsFile) `
        @('configure-sine', 'output', 'wait', 'output', 'configure-square', 'output', 'wait', 'output') 2 @{ function = 'SQU'; frequency_hz = 2000; amplitude = 0.1 } -AllowOutputOn -Waits @(1, 1)
    New-BasicRecipe 'frequency-step' @('run-frequency-step', '--start-frequency-hz', '1000', '--stop-frequency-hz', '3000', '--frequency-step-hz', '1000', '--dwell-s', '1') `
        @('run-sine-list-sweep-once') 3 @{ function = 'SIN'; frequency_hz = 1000 } `
        -AllowOutputOn `
        -Values @{ frequencies_hz = @(1000, 2000, 3000); dwell_s = 1; trigger_source = 'immediate'; seconds = 3; output_state = 'off' }
    New-BasicRecipe 'frequency-step-descending' @('run-frequency-step', '--start-frequency-hz', '3000', '--stop-frequency-hz', '1000', '--frequency-step-hz', '1000', '--dwell-s', '1') `
        @('run-sine-list-sweep-once') 3 @{ function = 'SIN'; frequency_hz = 3000 } `
        -AllowOutputOn `
        -Values @{ frequencies_hz = @(3000, 2000, 1000); dwell_s = 1; trigger_source = 'immediate'; seconds = 3; output_state = 'off' }
    $presetFunctions = [ordered]@{ square = 'SQU'; sine = 'SIN'; triangle = 'TRI' }
    foreach ($preset in $presetFunctions.Keys) {
        $name = if ($preset -eq 'square') { 'quick-output-preset' } else { "quick-output-preset-$preset" }
        $values = @{ frequency_hz = 1000; amplitude_vpp = 0.1; offset_v = 0; load = 'high-z' }
        if ($preset -eq 'square') { $values.duty_cycle_percent = 50 }
        New-BasicRecipe $name @('apply-quick-output-preset', '--preset', $preset) @("configure-$preset") 0 `
            @{ function = $presetFunctions[$preset]; frequency_hz = 1000; amplitude = 0.1; offset_v = 0; load = 'high-z' } -Values $values
    }
}

function Assert-BasicWorkflowResult {
    param($Payload, $Intent, [int]$Channel, [switch]$DryRun)
    $count = @($Intent.actions).Count
    $total = $count * $Intent.loop_count
    if ($Payload.step_count -ne $count -or $Payload.loop_count -ne $Intent.loop_count -or
        $Payload.execution_units -ne $total -or $Payload.total_wait_seconds -ne $Intent.wait_seconds -or
        (@($Payload.channels) -join ',') -cne [string]$Channel) {
        throw 'Basic workflow did not report the expected steps, wait, cycles, or channel.'
    }
    if ($DryRun) {
        if ($Payload.executed -ne $false -or $Payload.status -cne 'planned' -or $null -ne $Payload.cleanup) {
            throw 'Invalid hardware-free basic workflow plan.'
        }
        $steps = @($Payload.steps)
        $actions = $Intent.actions
    } else {
        if ($Payload.executed -ne $true -or $Payload.status -cne 'completed' -or
            $Payload.completed_loops -ne $Intent.loop_count -or $Payload.completed_step_executions -ne $total -or
            $null -eq $Payload.cleanup -or @($Payload.cleanup.errors).Count -ne 0 -or
            (@($Payload.cleanup.confirmed_off_channels) -join ',') -cne [string]$Channel) {
            throw 'Basic workflow did not complete with confirmed output OFF.'
        }
        $steps = @($Payload.results)
        $actions = @($Intent.actions) * $Intent.loop_count
    }
    if (($steps.action -join ',') -cne ($actions -join ',')) { throw 'Unexpected workflow step order.' }

    $expectedWaits = @($Intent.waits) * $(if ($DryRun) { 1 } else { $Intent.loop_count })
    $waitSteps = @($steps | Where-Object action -CEQ 'wait')
    if ($waitSteps.Count -ne $expectedWaits.Count) { throw 'Unexpected workflow wait count.' }
    for ($i = 0; $i -lt $waitSteps.Count; $i++) {
        if ($waitSteps[$i].seconds -ne $expectedWaits[$i]) { throw 'Unexpected workflow wait duration.' }
    }

    $index = 0
    foreach ($outputStep in @($steps | Where-Object action -CEQ 'output')) {
        $expectedOn = $index % 2 -eq 0
        $index += 1
        if (($DryRun -and $outputStep.enabled -ne $expectedOn) -or
            (-not $DryRun -and $outputStep.output_state -cne $(if ($expectedOn) { 'on' } else { 'off' }))) {
            throw 'Unexpected explicit output state.'
        }
    }
    foreach ($key in $Intent.values.Keys) {
        if ($key -eq 'ramp_points') {
            $updates = @($steps | Where-Object action -CEQ 'update-sine-amplitude')
            $actual = @($steps[0].amplitude_vpp) + @($updates.amplitude_vpp)
            if (-not $DryRun -and @($updates | Where-Object output_state -CNE 'on').Count) {
                throw 'Amplitude changed without output ON.'
            }
        } else {
            $actual = $steps[0].$key
        }
        $expected = $Intent.values[$key]
        if ($expected -is [string]) {
            if ($actual -cne $expected) { throw "Unexpected basic workflow value $key." }
            continue
        }
        $actualValues = @($actual)
        $expectedValues = @($expected)
        if ($actualValues.Count -ne $expectedValues.Count) { throw "Unexpected basic workflow value count for $key." }
        for ($point = 0; $point -lt $expectedValues.Count; $point++) {
            if ($null -eq $actualValues[$point] -or [double]$actualValues[$point] -ne [double]$expectedValues[$point]) {
                throw "Unexpected basic workflow value $key."
            }
        }
    }
}

function Get-FullValidationInventory {
    param(
        [Parameter(Mandatory = $true)][int[]]$Channels,
        [string[]]$Modes = $script:FullValidationModes,
        [string]$ModelId = '',
        $ArbitraryFixtures = $null,
        [string]$SequenceFixtureDirectory
    )

    # Recipes contain public CLI arguments only; Core owns admission and SCPI.
    $voltage = @('--amplitude-vpp', '0.1', '--offset-v', '0', '--load', '50')
    $periodic = @('--frequency-hz', '1000') + $voltage
    $sine = @('configure-sine') + $periodic
    $prbs = @('configure-prbs', '--bit-rate-bps', '10000') + $voltage
    $pulseSharedEdge = @('configure-pulse', '--frequency-hz', '1000', '--pulse-width-s', '0.0001', '--edge-time-s', '0.00000005') + $voltage
    $pulseIndependentEdges = @('configure-pulse', '--frequency-hz', '1000', '--pulse-width-s', '0.0001', '--leading-edge-s', '0.00000004', '--trailing-edge-s', '0.00000006') + $voltage
    $recipes = [System.Collections.ArrayList]::new()
    function Add-Recipe {
        param($Name, $Family, $Steps, [bool]$Parity = $false, $Observation = $null,
            [switch]$ObservationRequired, [switch]$AllowOutputOn, [int]$HoldSeconds = 0)
        [void]$recipes.Add([pscustomobject]@{
            name = $Name; family = $Family; steps = @($Steps); parity = $Parity; observation = $Observation
            observation_required = [bool]$ObservationRequired
            allow_output_on = [bool]$AllowOutputOn; hold_seconds = $HoldSeconds
        })
    }
    function New-Step {
        param([string[]]$Arguments, [hashtable]$Readback = @{}, [hashtable]$Result = @{})
        return [pscustomobject]@{ arguments = $Arguments; readback = $Readback; result = $Result }
    }
    function Get-TrackingReadback {
        param([string]$Mode, [int]$ReferenceChannel, [string]$Channel)
        # The 33510B and 33512B report tracking only on the reference channel.
        if ($Mode -ne 'off' -and $ModelId -in @('keysight-33510b', 'keysight-33512b') -and
            [int]$Channel -ne $ReferenceChannel) { return 'off' }
        return $Mode
    }
    function New-SequenceCase {
        param([int]$Channel, [string]$Kind, [object[]]$Actions, [hashtable]$Readback,
            [string]$Family = 'software-sequence', [switch]$Dual, [switch]$AllowOutputOn)
        $name = "$Family-$Kind"
        $document = @{ version = 1; steps = @($Actions) }
        $args = @('run-software-sequence')
        if ($SequenceFixtureDirectory) {
            [void][IO.Directory]::CreateDirectory($SequenceFixtureDirectory)
            $path = Join-Path $SequenceFixtureDirectory "ch$Channel-$name.json"
            Write-Utf8NoBomText -LiteralPath $path -Text ($document | ConvertTo-Json -Depth 10 -Compress)
            $args += @('--file', $path)
        }
        $step = New-Step $args $Readback
        $intent = Get-SoftwareSequenceIntent $document
        if ($Dual) {
            $intent['channels'] = @(1, 2)
            $checks = [System.Collections.Generic.List[object]]::new()
            function Add-JointCheck {
                param([int]$Index, [string[]]$Path, $Value)
                $checks.Add(@{ index=$Index; path=$Path; value=$Value })
            }
            $statusIndices = @(for ($i=0; $i -lt $Actions.Count; $i++) {
                $action = $Actions[$i]
                if ($action.action -eq 'output') {
                    $expected = if ($action.arguments.enabled) { 'on' } else { 'off' }
                    foreach ($ch in @('1','2')) { Add-JointCheck $i @('output_states',$ch) $expected }
                } elseif ($action.action -eq 'phase-sync') {
                    Add-JointCheck $i @('phase_settings_preserved') $true
                } elseif ($action.action -eq 'dual-channel-status') {
                    foreach ($ch in @('1','2')) { Add-JointCheck $i @('channel_status',$ch,'output_state') 'off' }
                    $i
                } elseif ($action.action -eq 'configure-frequency-coupling') {
                    Add-JointCheck $i @('frequency_coupling','enabled') ($action.arguments.state -eq 'on')
                } elseif ($action.action -eq 'configure-voltage-coupling') {
                    Add-JointCheck $i @('voltage_coupling') ($action.arguments.state -eq 'on')
                } elseif ($action.action -eq 'configure-tracking') {
                    $mode = if ($action.arguments.mode -eq 'invert') { 'inv' } else { $action.arguments.mode }
                    $reference = if ($action.arguments.ContainsKey('reference_channel')) {
                        [int]$action.arguments.reference_channel
                    } else { 1 }
                    foreach ($ch in @('1','2')) {
                        Add-JointCheck $i @('channel_status',$ch,'tracking') (Get-TrackingReadback $mode $reference $ch)
                    }
                } elseif ($action.action -eq 'configure-combine') {
                    Add-JointCheck $i @('channel_status',([string]$action.arguments.channel),'combine_source') $action.arguments.source
                } elseif ($action.action -eq 'readback-advanced') {
                    $modulation = $Kind -replace '^modulation-'
                    Add-JointCheck $i @('advanced_mode') $modulation.ToUpperInvariant()
                    foreach ($key in $modulations[$modulation].Keys) {
                        Add-JointCheck $i @('settings', $key) $modulations[$modulation][$key]
                    }
                }
            })
            if ($Kind -eq 'phase-output') {
                Add-JointCheck $statusIndices[0] @('channel_status','1','phase_deg') 0
                Add-JointCheck $statusIndices[0] @('channel_status','2','phase_deg') 90
            } elseif ($Kind -eq 'frequency-ratio-offset') {
                Add-JointCheck $statusIndices[0] @('frequency_coupling','enabled') $true
                Add-JointCheck $statusIndices[0] @('frequency_coupling','mode') 'ratio'
                Add-JointCheck $statusIndices[0] @('channel_status','1','frequency_hz') 2000
                Add-JointCheck $statusIndices[0] @('channel_status','2','frequency_hz') 4000
                Add-JointCheck $statusIndices[1] @('frequency_coupling','mode') 'offset'
                Add-JointCheck $statusIndices[1] @('channel_status','1','frequency_hz') 1500
                Add-JointCheck $statusIndices[1] @('channel_status','2','frequency_hz') 2000
            } elseif ($Kind -eq 'voltage-coupling' -or $Kind -like 'tracking-*') {
                foreach ($ch in @('1','2')) {
                    Add-JointCheck $statusIndices[0] @('channel_status',$ch,'amplitude_vpp') 0.2
                    Add-JointCheck $statusIndices[0] @('channel_status',$ch,'offset_v') 0.05
                }
                if ($Kind -eq 'voltage-coupling') {
                    Add-JointCheck $statusIndices[0] @('voltage_coupling') $true
                } else {
                    $mode = if ($Kind -eq 'tracking-invert') { 'inv' } else { 'on' }
                    $reference = 1
                    foreach ($action in $Actions) {
                        if ($action.action -eq 'configure-tracking' -and $action.arguments.mode -ne 'off') {
                            $reference = if ($action.arguments.ContainsKey('reference_channel')) {
                                [int]$action.arguments.reference_channel
                            } else { 1 }
                        }
                    }
                    foreach ($ch in @('1','2')) {
                        Add-JointCheck $statusIndices[0] @('channel_status',$ch,'tracking') (Get-TrackingReadback $mode $reference $ch)
                        Add-JointCheck $statusIndices[0] @('channel_status',$ch,'frequency_hz') 2000
                    }
                    Add-JointCheck $statusIndices[0] @('channel_status','1','polarity') 'NORM'
                    $polarity = if ($Kind -eq 'tracking-invert') { 'INV' } else { 'NORM' }
                    Add-JointCheck $statusIndices[0] @('channel_status','2','polarity') $polarity
                }
            } elseif ($Kind -like 'combine-ch*') {
                $receiver = $Kind.Substring($Kind.Length - 1)
                Add-JointCheck $statusIndices[0] @('channel_status',$receiver,'combine_source') "ch$(3 - [int]$receiver)"
            }
            $intent['joint_checks'] = @($checks.ToArray())
        } elseif ($Family -eq 'static' -and $Kind -eq 'phase-sync') {
            # A single-channel phase sync is a joint primary/modulation event.
            # Reuse the existing sequence result checks without marking CH2.
            $intent['joint_checks'] = @(
                @{index=1;path=@('phase_settings_preserved');value=$true},
                @{index=1;path=@('output_state');value='off'},
                @{index=5;path=@('advanced_mode');value='SUM'},
                @{index=5;path=@('settings','source');value='internal'},
                @{index=5;path=@('settings','shape');value='sine'},
                @{index=5;path=@('settings','internal_frequency_hz');value=1000},
                @{index=5;path=@('settings','amplitude_percent');value=50}
            )
        }
        $step | Add-Member -NotePropertyName sequence_intent -NotePropertyValue $intent
        $recipe = [pscustomobject]@{
            name = "ch$Channel/$name"; family = $Family
            channel = $Channel; required = $true; steps = @($step); observation = $null; allow_output_on = [bool]$AllowOutputOn
        }
        if ($Dual) { $recipe | Add-Member -NotePropertyName dual_channel -NotePropertyValue $true }
        return $recipe
    }

    if ($Channels.Count -eq 1 -and 'static' -in $Modes) {
        New-SequenceCase 1 'phase-sync' @(
            @{action='configure-sine';arguments=@{channel=1;frequency_hz=1000;amplitude_vpp=0.1;offset_v=0;phase_deg=0;load='50';sum=@{source='internal';shape='sine';modulation_frequency_hz=1000;amplitude_percent=50}}},
            @{action='phase-sync';arguments=@{}},
            @{action='output';arguments=@{channel=1;enabled=$true}},
            @{action='wait';arguments=@{seconds=3}},
            @{action='output';arguments=@{channel=1;enabled=$false}},
            @{action='readback-advanced';arguments=@{channel=1}}
        ) @{} -Family 'static' -AllowOutputOn
    }
    if ($Channels.Count -eq 2 -and ('dual-channel' -in $Modes -or 'software-sequence' -in $Modes)) {
        # One sequence preserves simulator state across dependent operations.
        function Joint-Step {
            param([string]$Action, [hashtable]$Arguments = @{})
            @{ action = $Action; arguments = $Arguments }
        }
        function Joint-Sine {
            param([int]$Channel, [double]$Frequency = 1000, [double]$Phase = 0)
            Joint-Step 'configure-sine' @{channel=$Channel; frequency_hz=$Frequency; amplitude_vpp=0.1; offset_v=0; phase_deg=$Phase; load='50'}
        }
        $base = @((Joint-Sine 1), (Joint-Sine 2))
        $on = Joint-Step 'output' @{channel='all'; enabled=$true}
        $off = Joint-Step 'output' @{channel='all'; enabled=$false}
        $wait = Joint-Step 'wait' @{seconds=3}
        $status = Joint-Step 'dual-channel-status'
        $phase = Joint-Step 'phase-sync'
        if ('dual-channel' -in $Modes) {
            New-SequenceCase 1 'phase-output' @((Joint-Sine 1), (Joint-Sine 2 1000 90), $phase, $on, $wait, $off, $status) @{} -Family 'dual-channel' -Dual -AllowOutputOn
            $burstSteps = @(foreach ($ch in @(1, 2)) {
                Joint-Step 'configure-sine' @{
                    channel=$ch; frequency_hz=1000; amplitude_vpp=0.1; verify_readback=$true
                    burst=@{mode='counted'; count=5; trigger_source='bus'}
                }
            })
            New-SequenceCase 1 'bus-trigger' @($burstSteps + @($on, (Joint-Step 'trigger'), $wait, $off)) @{} -Family 'dual-channel' -Dual -AllowOutputOn
            New-SequenceCase 1 'frequency-ratio-offset' @($base + @(
                (Joint-Step 'configure-frequency-coupling' @{state='on';mode='ratio';ratio=2;reference_channel=1}),
                (Joint-Step 'update-coupled-frequency' @{channel=2;frequency_hz=4000}),
                $on,$wait,$off,$status, (Joint-Step 'configure-frequency-coupling' @{state='off'}),
                (Joint-Step 'configure-frequency-coupling' @{state='on';mode='offset';offset_hz=500;reference_channel=1}),
                (Joint-Step 'update-coupled-frequency' @{channel=1;frequency_hz=1500}),
                $on,$wait,$off,$status, (Joint-Step 'configure-frequency-coupling' @{state='off'})
            )) @{} -Family 'dual-channel' -Dual -AllowOutputOn
            New-SequenceCase 1 'voltage-coupling' @($base + @(
                (Joint-Step 'configure-voltage-coupling' @{state='on'}),
                (Joint-Step 'update-coupled-voltage' @{channel=2;amplitude_vpp=0.2;offset_v=0.05}),
                $on,$wait,$off,$status,(Joint-Step 'configure-voltage-coupling' @{state='off'})
            )) @{} -Family 'dual-channel' -Dual -AllowOutputOn
            foreach ($trackingMode in @('on','invert')) {
                New-SequenceCase 1 "tracking-$trackingMode" @($base + @(
                    (Joint-Step 'configure-tracking' @{mode=$trackingMode;reference_channel=1}),
                    (Joint-Step 'configure-tracked-waveform' @{waveform='sine';arguments=@{channel=1;frequency_hz=2000;amplitude_vpp=0.2;offset_v=0.05}}),
                    $phase,$on,$wait,$off,$status,(Joint-Step 'configure-tracking' @{mode='off';reference_channel=1})
                )) @{} -Family 'dual-channel' -Dual -AllowOutputOn
            }
            $modulations = [ordered]@{
                am=@{depth_percent=40}; fm=@{deviation_hz=50}; pm=@{deviation_deg=30};
                pwm=@{deviation_s=0.000001}; sum=@{amplitude_percent=20}
            }
            foreach ($kind in $modulations.Keys) {
                $receiver = if ($kind -in @('fm','sum')) { 2 } else { 1 }
                $source = 3 - $receiver
                $mod = $modulations[$kind]; $mod['source'] = "ch$source"
                $args = @{channel=$receiver;frequency_hz=10000;amplitude_vpp=0.1}
                $args[$kind] = $mod
                $waveform = if ($kind -eq 'pwm') { $args['pulse_width_s']=0.000025; 'pulse' } else { 'sine' }
                New-SequenceCase 1 "modulation-$kind" @(
                    (Joint-Sine $source 100), (Joint-Step "configure-$waveform" $args),
                    $on,$wait,$off,(Joint-Step 'readback-advanced' @{channel=$receiver}),
                    (Joint-Sine $receiver),$status
                ) @{} -Family 'dual-channel' -Dual -AllowOutputOn
            }
            foreach ($receiver in @(1,2)) {
                $source = 3 - $receiver
                New-SequenceCase 1 "combine-ch$receiver" @(
                    (Joint-Sine $receiver 1000),(Joint-Sine $source 2000),
                    (Joint-Step 'configure-combine' @{channel=$receiver;source="ch$source"}),
                    $on,$wait,$off,$status,
                    (Joint-Step 'configure-combine' @{channel=$receiver;source='none'}),(Joint-Sine $receiver)
                ) @{} -Family 'dual-channel' -Dual -AllowOutputOn
            }
        }
        if ('software-sequence' -in $Modes) {
            New-SequenceCase 1 'dual-channel' @($base + @($phase,$on,$wait,$off,$status)) @{} -Family 'software-sequence' -Dual -AllowOutputOn
        }
    }
    Add-Recipe 'status' 'inspection' @((New-Step @('status'))) $true
    $outputOn = New-Step @('output', '--state', 'on') @{ output_state = 'on' }
    $functions = @{ sine = 'SIN'; square = 'SQU'; ramp = 'RAMP'; triangle = 'TRI'; pulse = 'PULS'; dc = 'DC'; noise = 'NOIS'; prbs = 'PRBS' }
    foreach ($wave in @('sine', 'square', 'ramp', 'triangle', 'pulse', 'dc', 'noise', 'prbs')) {
        $args = @("configure-$wave") + $voltage
        $readback = @{ function = $functions[$wave]; offset_v = 0; load = '50' }
        if ($wave -eq 'dc') {
            $args = @('configure-dc', '--voltage-v', '0.125', '--load', '50')
            $readback.offset_v = 0.125
        } else {
            $readback.amplitude = 0.1
            $readback.amplitude_unit = 'VPP'
            if ($wave -eq 'noise') {
                $args += @('--bandwidth-hz', '10000'); $readback.bandwidth_hz = 10000
            } elseif ($wave -eq 'prbs') {
                $args += @('--bit-rate-bps', '10000'); $readback.bit_rate_bps = 10000
            } else {
                $args += @('--frequency-hz', '1000'); $readback.frequency_hz = 1000
                if ($wave -eq 'pulse') { $args = $pulseIndependentEdges }
            }
        }
        $result = @{}
        switch ($wave) {
            'sine' { $args += @('--phase-deg', '45'); $result.phase_deg = 45 }
            'square' { $args += @('--duty-cycle-percent', '30'); $result.duty_cycle_percent = 30 }
            'ramp' { $args += @('--symmetry-percent', '30'); $result.symmetry_percent = 30 }
            'triangle' {
                $args = @('configure-triangle', '--frequency-hz', '1000', '--high-level-v', '0.075', '--low-level-v', '-0.025', '--load', '50')
                $readback.offset_v = 0.025
            }
            'prbs' {
                $args = $prbs + @('--pattern', 'PN9', '--edge-time-s', '0.00000005', '--verify-waveform-readback')
                $result = @{ pattern = 'PN9'; edge_time_s = 0.00000005; waveform_readback_verified = $true }
            }
        }
        if ($wave -in @('square', 'ramp', 'triangle', 'pulse')) {
            $args += @('--phase-deg', '45')
            $result.phase_deg = 45
        }
        if ($wave -in @('square', 'ramp', 'triangle')) {
            $args += '--verify-waveform-readback'
            $result.waveform_readback_verified = $true
        }
        $step = New-Step $args $readback $result
        $settings = $readback.Clone()
        $settings.Remove('function')
        $settings.output_state = 'off'
        if ($wave -eq 'dc') {
            $settings.voltage_v = $readback.offset_v
        } else {
            $settings.high_level_v = $readback.offset_v + $readback.amplitude / 2
            $settings.low_level_v = $readback.offset_v - $readback.amplitude / 2
        }
        foreach ($key in @('phase_deg', 'duty_cycle_percent', 'symmetry_percent', 'pattern', 'edge_time_s')) {
            if ($result.ContainsKey($key)) { $settings[$key] = $result[$key] }
        }
        if ($result.ContainsKey('phase_deg')) { $settings.phase_unit = 'DEG' }
        if ($wave -eq 'pulse') {
            $settings.pulse_width_s = [double](Get-AdvancedOption $args '--pulse-width-s')
            $settings.leading_edge_s = [double](Get-AdvancedOption $args '--leading-edge-s')
            $settings.trailing_edge_s = [double](Get-AdvancedOption $args '--trailing-edge-s')
        }
        $step | Add-Member -NotePropertyName settings_expected -NotePropertyValue @{ command = 'readback-waveform'; function = $readback.function; settings = $settings }
        Add-Recipe "static-$wave" 'static' @($step) ($wave -eq 'sine')
    }
    $prbsReadback = @{ function = 'PRBS'; bit_rate_bps = 10000; amplitude = 0.1; amplitude_unit = 'VPP'; offset_v = 0; load = '50' }
    foreach ($pattern in @('PN7', 'PN11', 'PN15', 'PN20', 'PN23')) {
        Add-Recipe "static-prbs-$($pattern.ToLowerInvariant())" 'static' @(
            (New-Step ($prbs + @('--pattern', $pattern, '--verify-waveform-readback')) $prbsReadback @{
                pattern = $pattern; waveform_readback_verified = $true
            })
        )
    }
    $modulations = [ordered]@{
        am = @('--am-frequency', '10', '--am-depth', '20')
        'am-dssc' = @('--am-frequency', '10', '--am-depth', '20', '--am-type', 'dssc')
        fm = @('--fm-frequency', '10', '--fm-deviation', '100')
        pm = @('--pm-frequency', '10', '--pm-deviation-deg', '30')
        fsk = @('--fsk-hop-frequency', '2000', '--fsk-rate', '10')
        bpsk = @('--bpsk-phase-shift-deg', '90', '--bpsk-rate', '10')
        pwm = @('--pwm-frequency', '10', '--pwm-deviation-s', '0.00002')
        sum = @('--sum-frequency', '10', '--sum-amplitude-percent', '10')
    }
    foreach ($mode in $modulations.Keys) {
        $carrier = if ($mode -eq 'pwm') { $pulseSharedEdge } else { $sine }
        $modeName = ($mode -split '-')[0]
        $result = @{ "${modeName}_enabled" = $true }
        if ($modeName -eq 'am') { $result.am_type = if ($mode -eq 'am-dssc') { 'dssc' } else { 'normal' } }
        $readback = @{ function = $(if ($mode -eq 'pwm') { 'PULS' } else { 'SIN' }); frequency_hz = 1000; amplitude = 0.1; amplitude_unit = 'VPP'; offset_v = 0; load = '50' }
        Add-Recipe "modulation-$mode" 'modulation' @((New-Step ($carrier + $modulations[$mode]) $readback $result)) ($mode -eq 'am')
    }
    foreach ($variant in @(
        @{ mode = 'am'; wave = 'square'; shape = 'square' },
        @{ mode = 'fm'; wave = 'ramp'; shape = 'up-ramp' },
        @{ mode = 'pm'; wave = 'triangle'; shape = 'down-ramp' },
        @{ mode = 'fsk'; wave = 'square' },
        @{ mode = 'bpsk'; wave = 'triangle' },
        @{ mode = 'pwm'; wave = 'pulse'; shape = 'triangle' },
        @{ mode = 'sum'; wave = 'pulse'; shape = 'square' }
    )) {
        $mode = $variant.mode
        $wave = $variant.wave
        $carrier = if ($wave -eq 'pulse') { $pulseSharedEdge } else { @("configure-$wave") + $periodic }
        $args = $carrier + $modulations[$mode]
        $result = @{}
        $result[$mode + '_enabled'] = $true
        if ($variant.ContainsKey('shape')) {
            $args += @("--$mode-shape", $variant.shape)
            $result[$mode + '_shape'] = $variant.shape
        }
        $readback = @{ function = $functions[$wave]; frequency_hz = 1000; amplitude = 0.1; amplitude_unit = 'VPP'; offset_v = 0; load = '50' }
        Add-Recipe "modulation-$mode-$wave" 'modulation' @((New-Step $args $readback $result))
    }

    Add-Recipe 'configure-output' 'output-config' @(
        (New-Step @('configure-output', '--load', 'high-z', '--polarity', 'inverted', '--voltage-limits', 'off', '--autorange', 'off') @{ load = 'high-z' } @{ polarity = 'inverted'; voltage_limits_enabled = $false; autorange_enabled = $false }),
        (New-Step @('configure-output', '--load', '1000', '--voltage-limits', 'off') @{ load = '1000' } @{ load = '1000' }),
        (New-Step @('configure-output', '--load', '50', '--polarity', 'normal', '--voltage-limit-low', '-1', '--voltage-limit-high', '1', '--voltage-limits', 'on', '--autorange', 'on') @{ load = '50' } @{ polarity = 'normal'; voltage_limit_low = -1; voltage_limit_high = 1; voltage_limits_enabled = $true; autorange_enabled = $true }),
        (New-Step @('configure-output', '--voltage-limits', 'off') @{ load = '50' } @{ voltage_limits_enabled = $false })
    ) $true

    $burstPulse = @('configure-pulse', '--frequency-hz', '1', '--pulse-width-s', '0.2') + $voltage
    $pulseReadback = @{ function = 'PULS'; frequency_hz = 1; amplitude = 0.1; amplitude_unit = 'VPP'; offset_v = 0; load = '50' }
    $sineReadback = @{ function = 'SIN'; frequency_hz = 1000; amplitude = 0.1; amplitude_unit = 'VPP'; offset_v = 0; load = '50' }
    foreach ($source in @('immediate', 'bus', 'timer', 'external')) {
        $carrier = if ($source -eq 'immediate') { $sine } else { $burstPulse }
        $readback = if ($source -eq 'immediate') { $sineReadback } else { $pulseReadback }
        $args = $carrier + @('--burst-count', '3', '--burst-trigger-source', $source)
        if ($source -eq 'immediate') { $args += @('--burst-period-s', '0.1', '--burst-trigger-delay-s', '0') }
        if ($source -eq 'timer') { $args += @('--burst-trigger-timer-s', '5') }
        if ($source -eq 'external') { $args += @('--burst-trigger-slope', 'positive') }
        $result = @{ burst_mode = 'counted'; burst_count = 3; burst_trigger_source = $source }
        if ($source -eq 'immediate') {
            $result.burst_start_phase_deg = 0
            $result.burst_trigger_delay_s = 0
        }
        if ($source -eq 'external') { $result.burst_trigger_slope = 'positive' }
        $steps = @((New-Step $args $readback $result))
        $allowOutputOn = $source -in @('bus', 'timer', 'external')
        $observation = if ($source -eq 'external') {
            @{ input = 'external-trigger'; idle = 'low'; action = 'Send one rising-edge trigger, then wait for the burst to finish.'; expected = 'No pulses before the external edge, then exactly three pulses followed by idle.'; seconds = 20 }
        }
        $holdSeconds = switch ($source) { 'bus' { 5 }; 'timer' { 14 }; default { 0 } }
        if ($allowOutputOn) { $steps += $outputOn }
        if ($source -eq 'bus') { $steps += New-Step @('trigger') @{ output_state = 'on' } }
        Add-Recipe "burst-$source" 'burst' $steps ($source -eq 'immediate') -Observation $observation `
            -ObservationRequired:($source -eq 'external') -AllowOutputOn:$allowOutputOn -HoldSeconds $holdSeconds
    }
    $fallingEdge = $burstPulse + @('--burst-count', '3', '--burst-trigger-source', 'external', '--burst-trigger-slope', 'negative')
    Add-Recipe 'burst-external-negative' 'burst' @(
        (New-Step $fallingEdge $pulseReadback @{ burst_mode = 'counted'; burst_count = 3; burst_trigger_slope = 'negative' }),
        $outputOn
    ) -AllowOutputOn -ObservationRequired -Observation @{
        input = 'external-trigger'
        idle = 'high'
        action = 'Send one falling-edge trigger, then wait for the burst to finish.'
        expected = 'No pulses before the external edge, then exactly three pulses followed by idle.'
        seconds = 20
    }
    foreach ($polarity in @('normal', 'inverted')) {
        $name = if ($polarity -eq 'normal') { 'burst-gated' } else { 'burst-gated-inverted' }
        $levels = if ($polarity -eq 'normal') { 'low to high to low' } else { 'high to low to high' }
        Add-Recipe $name 'burst' @(
            (New-Step ($burstPulse + @('--gated-burst', '--gate-polarity', $polarity)) $pulseReadback @{ burst_mode = 'gated'; burst_gate_polarity = $polarity }),
            $outputOn
        ) -AllowOutputOn -ObservationRequired -Observation @{
            input = 'external-gate'
            idle = if ($polarity -eq 'normal') { 'low' } else { 'high' }
            action = "Switch the gate $levels, holding the active level for several seconds."
            expected = 'Pulses continue while the gate is active and stop after the current cycle when it becomes inactive.'
            seconds = 20
        }
    }
    Add-Recipe 'burst-counted-start-phase' 'burst' @(
        (New-Step ($sine + @('--burst-count', '3', '--burst-period-s', '0.1', '--burst-start-phase-deg', '90')) $sineReadback @{
            burst_mode = 'counted'; burst_start_phase_deg = 90
        })
    )
    Add-Recipe 'burst-gated-start-phase' 'burst' @(
        (New-Step ($sine + @('--gated-burst', '--gate-polarity', 'normal', '--burst-start-phase-deg', '45.1')) $sineReadback @{
            burst_mode = 'gated'; burst_start_phase_deg = 45.1
        })
    )
    foreach ($wave in @('square', 'ramp', 'triangle', 'prbs')) {
        $readback = $sineReadback.Clone()
        $readback.function = $functions[$wave]
        if ($wave -eq 'prbs') {
            $args = $prbs
            $readback = $prbsReadback
        } else {
            $args = @("configure-$wave") + $periodic
        }
        $args += @('--burst-count', '3')
        $result = @{ burst_mode = 'counted'; burst_count = 3 }
        if ($wave -eq 'square') {
            $args += @('--burst-trigger-source', 'bus', '--burst-trigger-delay-s', '0.1')
            $result.burst_trigger_source = 'bus'
            $result.burst_trigger_delay_s = 0.1
        } else {
            $args += @('--burst-period-s', '0.1')
        }
        Add-Recipe "burst-$wave" 'burst' @((New-Step $args $readback $result))
    }
    foreach ($variant in @(
        'sine-linear', 'sine-logarithmic', 'sine-bus', 'sine-timer',
        'square-linear', 'ramp-linear', 'triangle-linear',
        'square-logarithmic', 'ramp-logarithmic', 'triangle-logarithmic'
    )) {
        $wave, $option = $variant.Split('-')
        $spacing = if ($option -eq 'logarithmic') { 'logarithmic' } else { 'linear' }
        $triggered = $option -in @('bus', 'timer')
        $sweepTime = if ($triggered) { '1' } else { '0.1' }
        $args = @("configure-$wave-sweep", '--start-frequency-hz', '2', '--stop-frequency-hz', '8', '--spacing', $spacing, '--sweep-time-s', $sweepTime) + $voltage
        if ($triggered) { $args += @('--trigger-source', $option, '--hold-time-s', '0.2', '--return-time-s', '0.2') }
        if ($option -eq 'timer') { $args += @('--trigger-timer-s', '2') }
        $readback = @{ function = $functions[$wave]; amplitude = 0.1; amplitude_unit = 'VPP'; offset_v = 0; load = '50' }
        $result = @{ spacing = $spacing }
        if ($triggered) { $result += @{ trigger_source = $option; hold_time_s = 0.2; return_time_s = 0.2 } }
        if ($spacing -eq 'logarithmic') {
            switch ($wave) {
                'square' {
                    $args += @('--duty-cycle-percent', '30', '--trigger-delay-s', '0', '--verify-waveform-readback')
                    $result += @{ duty_cycle_percent = 30; trigger_delay_s = 0; waveform_readback_verified = $true }
                }
                'ramp' {
                    $args += @('--symmetry-percent', '30', '--trigger-delay-s', '0.1', '--verify-waveform-readback')
                    $result += @{ symmetry_percent = 30; trigger_delay_s = 0.1; waveform_readback_verified = $true }
                }
            }
        }
        $steps = @((New-Step $args $readback $result))
        $holdSeconds = 0
        if ($triggered) {
            $steps += $outputOn
            if ($option -eq 'bus') { $steps += New-Step @('trigger') @{ output_state = 'on' } }
            $holdSeconds = 7
        }
        Add-Recipe "sweep-$variant" 'sweep' $steps ($variant -eq 'sine-linear') `
            -AllowOutputOn:$triggered -HoldSeconds $holdSeconds
    }
    $externalSweep = @(
        'configure-sine-sweep', '--start-frequency-hz', '2', '--stop-frequency-hz', '8',
        '--spacing', 'linear', '--sweep-time-s', '1', '--hold-time-s', '0.2',
        '--return-time-s', '0.2', '--trigger-source', 'external'
    ) + $voltage
    $sweepReadback = @{ function = 'SIN'; amplitude = 0.1; amplitude_unit = 'VPP'; offset_v = 0; load = '50' }
    foreach ($slope in @('positive', 'negative')) {
        $args = $externalSweep
        if ($slope -eq 'negative') { $args += @('--trigger-slope', $slope) }
        $edge = if ($slope -eq 'positive') { 'rising' } else { 'falling' }
        Add-Recipe "sweep-external-$slope" 'sweep' @(
            (New-Step $args $sweepReadback @{ spacing = 'linear'; trigger_source = 'external'; trigger_slope = $slope }),
            $outputOn
        ) -AllowOutputOn -ObservationRequired -Observation @{
            input = 'external-trigger'
            idle = if ($slope -eq 'positive') { 'low' } else { 'high' }
            action = "Observe the start frequency for several seconds, then send one $edge edge. After the sweep returns, restore the idle level to check the opposite edge."
            expected = 'The frequency stays at 2 Hz before the edge, sweeps once to 8 Hz, holds, returns to 2 Hz, and stays there on the opposite edge.'
            seconds = 20
        }
    }
    $steps = @()
    foreach ($wave in @('sine', 'square', 'ramp', 'triangle')) {
        $steps += New-Step (@("configure-$wave-list-sweep", '--frequencies-hz', '1000,1500,2000', '--dwell-s', '0.01') + $voltage) @{ function = $functions[$wave]; amplitude = 0.1; amplitude_unit = 'VPP'; offset_v = 0; load = '50' }
    }
    $steps += New-Step $sine @{ function = 'SIN'; frequency_hz = 1000; amplitude = 0.1; amplitude_unit = 'VPP'; offset_v = 0; load = '50' }
    Add-Recipe 'list-transition-cw-recovery' 'list-sweep' $steps $true
    $listTrigger = New-Step @('trigger') @{ output_state = 'on' }
    Add-Recipe 'list-bus-trigger' 'list-sweep' @(
        (New-Step (@('configure-sine-list-sweep', '--frequencies-hz', '2,5,8', '--trigger-source', 'bus') + $voltage) @{} @{ trigger_source = 'bus' }),
        $outputOn, $listTrigger, $listTrigger, $listTrigger
    ) -AllowOutputOn -HoldSeconds 4
    Add-Recipe 'output-control' 'output-control' @(
        (New-Step $sine @{ function = 'SIN'; frequency_hz = 1000; amplitude = 0.1; amplitude_unit = 'VPP'; offset_v = 0; load = '50' }),
        (New-Step @('output', '--state', 'on') @{ output_state = 'on' }),
        (New-Step @('output', '--state', 'off') @{ output_state = 'off' })
    ) $true -AllowOutputOn

    # Source-specific Sync configuration steps are filled in per channel below.
    Add-Recipe 'sync-configuration' 'sync-configuration' @() $true
    Add-Recipe 'sync-control' 'sync-control' @(
        (New-Step @('sync-output', '--state', 'on') @{} @{ sync_state = 'on'; readback_verified = $true }),
        (New-Step @('sync-output', '--state', 'off') @{} @{ sync_state = 'off'; readback_verified = $true })
    )

    if ($null -ne $ArbitraryFixtures) {
        $fixture = $ArbitraryFixtures
        $uploadA = New-Step @('upload-arbitrary', '--name', $fixture.nameA, '--file', $fixture.csv) @{} @{ sample_count = 16; output_state = 'off' }
        $uploadB = New-Step @('upload-arbitrary', '--name', $fixture.nameB, '--file', $fixture.csv) @{} @{ sample_count = 16; output_state = 'off' }
        $uploadC = New-Step @('upload-arbitrary', '--name', $fixture.nameC, '--file', $fixture.csv) @{} @{ sample_count = 16; output_state = 'off' }
        $uploadD = New-Step @('upload-arbitrary', '--name', $fixture.nameD, '--file', $fixture.csv) @{} @{ sample_count = 16; output_state = 'off' }
        $uploadE = New-Step @('upload-arbitrary', '--name', $fixture.nameE, '--file', $fixture.csv) @{} @{ sample_count = 16; output_state = 'off' }
        $uploadF = New-Step @('upload-arbitrary', '--name', $fixture.nameF, '--file', $fixture.csv) @{} @{ sample_count = 16; output_state = 'off' }
        $uploadG = New-Step @('upload-arbitrary', '--name', $fixture.nameG, '--file', $fixture.idleCsv) @{} @{ sample_count = 16; output_state = 'off' }
        $uploadH = New-Step @('upload-arbitrary', '--name', $fixture.nameH, '--file', $fixture.idleCsv) @{} @{ sample_count = 16; output_state = 'off' }
        Add-Recipe 'arbitrary-upload-configure' 'arbitrary' @(
            $uploadA,
            (New-Step @('list-arbitrary-memory')),
            (New-Step @('configure-arbitrary', '--name', $fixture.nameA, '--sample-rate-hz', '1000000', '--amplitude-vpp', '0.1', '--offset-v', '0', '--load', '50') @{ function = 'ARB'; output_state = 'off' } @{ output_state = 'off' })
        ) $true
        Add-Recipe 'arbitrary-clear' 'arbitrary' @(
            $uploadE,
            (New-Step @('list-arbitrary-memory')),
            (New-Step @('clear-arbitrary-memory', '--confirm-clear') @{ output_state = 'off' } @{ output_state = 'off' }),
            (New-Step @('list-arbitrary-memory'))
        )
        $builtinArgs = @('configure-arbitrary', '--name', 'SINC', '--load-builtin', '--sample-rate-hz', '1000000') + $voltage
        $builtinReadback = @{ function = 'ARB'; sample_rate_hz = 1000000; amplitude = 0.1; amplitude_unit = 'VPP'; offset_v = 0; load = '50'; output_state = 'off' }
        Add-Recipe 'arbitrary-builtin-select' 'arbitrary' @(
            (New-Step $builtinArgs $builtinReadback @{ name = 'SINC'; output_state = 'off'; builtin_loaded = $true }),
            (New-Step @('list-arbitrary-memory') @{} @{ builtin_catalog = @{ name = 'SINC'; path = 'INT:\BUILTIN\SINC.ARB' } }),
            (New-Step $builtinArgs $builtinReadback @{ name = 'SINC'; output_state = 'off'; builtin_loaded = $false })
        )
        foreach ($name in @('CARDIAC', 'EXP_RISE', 'EXP_FALL', 'GAUSSIAN', 'HAVERSINE', 'LORENTZ', 'D_LORENTZ', 'NEG_RAMP')) {
            $args = @('configure-arbitrary', '--name', $name, '--load-builtin', '--sample-rate-hz', '1000000') + $voltage
            Add-Recipe "arbitrary-builtin-$($name.ToLowerInvariant().Replace('_', '-'))" 'arbitrary' @(
                (New-Step $args $builtinReadback @{ name = $name; output_state = 'off' }),
                (New-Step @('list-arbitrary-memory') @{} @{ builtin_catalog = @{ name = $name; path = "INT:\BUILTIN\$name.ARB" } })
            )
        }
        $sequenceReadback = $builtinReadback.Clone()
        $triggeredSequenceReadback = $sequenceReadback.Clone()
        $triggeredSequenceReadback.sample_rate_hz = 1600
        Add-Recipe 'sequence-bus' 'sequence' @(
            $uploadB, $uploadC,
            (New-Step @('configure-arbitrary-sequence', '--file', $fixture.bus) $sequenceReadback @{ step_count = 4; trigger_source = 'bus'; output_state = 'off' })
        ) $true
        Add-Recipe 'sequence-bus-functional' 'sequence' @(
            $uploadG, $uploadF,
            (New-Step @('configure-arbitrary-sequence', '--file', $fixture.busFunctional) $triggeredSequenceReadback @{ step_count = 2; trigger_source = 'bus'; output_state = 'off' }),
            $outputOn,
            (New-Step @('trigger') @{ output_state = 'on' })
        ) -AllowOutputOn -HoldSeconds 8
        foreach ($slope in @('positive', 'negative')) {
            $name, $document, $idle, $edge = if ($slope -eq 'positive') {
                'sequence-external', $fixture.external, 'low', 'rising'
            } else {
                'sequence-external-negative', $fixture.externalNegative, 'high', 'falling'
            }
            Add-Recipe $name 'sequence' @(
                $uploadH, $uploadD,
                (New-Step @('configure-arbitrary-sequence', '--file', $document) $triggeredSequenceReadback @{
                    step_count = 2; trigger_source = 'external'; trigger_slope = $slope; output_state = 'off'
                }),
                $outputOn
            ) -AllowOutputOn -ObservationRequired -Observation @{
                input = 'external-trigger'; idle = $idle
                action = "Send one $edge edge; use a scope single-shot capture for the active waveform."
                expected = 'Only idle is present before the external edge; after triggering, capture the approximately 200 Hz waveform for about 2 seconds.'
                seconds = 8
            }
        }
    }

    # Reuse existing Full cases; only configure steps with an active Advanced Mode
    # opt into independent instrument/simulator readback.
    foreach ($recipe in $recipes) {
        if ($recipe.family -notin @('modulation', 'burst', 'sweep', 'list-sweep')) { continue }
        foreach ($step in $recipe.steps) {
            $command = [string]$step.arguments[0]
            if (-not $command.StartsWith('configure-')) { continue }
            # The final CW recovery in list-transition-cw-recovery is not
            # an Advanced Mode operation and must retain normal behavior.
            if ($recipe.family -eq 'list-sweep' -and $command -notlike '*-list-sweep') { continue }
            $step.arguments = @($step.arguments) + @('--verify-readback')
            $step.result['readback_verified'] = $true
            $step | Add-Member -NotePropertyName advanced_expected -NotePropertyValue (Get-AdvancedReadbackExpectation -Arguments $step.arguments)
        }
        if ($recipe.name -eq 'list-transition-cw-recovery') {
            $last = $recipe.steps[-1]
            $last | Add-Member -NotePropertyName advanced_expected -NotePropertyValue (Get-AdvancedReadbackExpectation -Arguments $last.arguments)
        }
    }
    foreach ($recipe in $recipes) {
        if ($recipe.family -eq 'output-config') {
            $settings = @{ output_state = 'off' }
            foreach ($step in $recipe.steps) {
                foreach ($key in $step.readback.Keys) { $settings[$key] = $step.readback[$key] }
                foreach ($key in $step.result.Keys) { $settings[$key] = $step.result[$key] }
                $step | Add-Member -NotePropertyName settings_expected -NotePropertyValue @{ command = 'readback-output'; settings = $settings.Clone() }
            }
        }
    }
    foreach ($channel in $Channels) {
        if ($channel -eq 1 -and 'basic-workflows' -in $Modes) {
            Get-BasicWorkflowValidationRecipes -Channel $channel -FixtureDirectory $SequenceFixtureDirectory
        }
        if ('software-sequence' -in $Modes) {
            $sineStep = @{
                action = 'configure-sine'
                arguments = @{ channel = $channel; frequency_hz = 1000; amplitude_vpp = 0.1; load = '50' }
            }
            $sweepStep = @{
                action = 'configure-sine-sweep'
                arguments = @{
                    channel = $channel; start_frequency_hz = 2; stop_frequency_hz = 8
                    spacing = 'linear'; sweep_time_s = 1; amplitude_vpp = 0.1; verify_readback = $true
                }
            }
            if ($channel -eq 1) {
                New-SequenceCase $channel 'basic' @(
                    $sineStep,
                    @{ action = 'output'; arguments = @{ channel = $channel; enabled = $true } },
                    @{ action = 'wait'; arguments = @{ seconds = 3 } },
                    @{ action = 'output'; arguments = @{ channel = $channel; enabled = $false } }
                ) @{ function = 'SIN'; frequency_hz = 1000; amplitude = 0.1; load = '50'; output_state = 'off' } -AllowOutputOn
                $modulated = @{
                    action = 'configure-sine'
                    arguments = $sineStep.arguments.Clone()
                }
                $modulated.arguments.am = @{ modulation_frequency_hz = 100; depth_percent = 50 }
                $modulated.arguments.verify_readback = $true
                New-SequenceCase $channel 'advanced' @(
                    $modulated,
                    $sweepStep
                ) @{ function = 'SIN'; output_state = 'off' }
                if ($null -ne $ArbitraryFixtures) {
                    $playback = @{
                        name = $ArbitraryFixtures.softwareWave
                        sample_rate_hz = 1000000; amplitude_vpp = 0.1; load = '50'
                    }
                    $native = $playback.Clone()
                    $native.version = 1
                    $native.name = $ArbitraryFixtures.softwareNative
                    $native.trigger_source = 'bus'
                    $native.steps = @(@{ waveform = $playback.name; play_control = 'once' })
                    $configure = $playback.Clone()
                    $configure.channel = $channel
                    New-SequenceCase $channel 'arbitrary' @(
                        @{ action = 'upload-arbitrary'; arguments = @{
                            channel = $channel; name = $playback.name; path = $ArbitraryFixtures.csv
                        } },
                        @{ action = 'configure-arbitrary'; arguments = $configure },
                        @{ action = 'configure-arbitrary-sequence'; arguments = @{ channel = $channel; document = $native } },
                        @{ action = 'list-arbitrary-memory'; arguments = @{ channel = $channel } }
                    ) $sequenceReadback
                }
            } else {
                New-SequenceCase $channel 'advanced' @(
                    $sweepStep,
                    @{ action = 'status'; arguments = @{ channel = $channel } }
                ) @{ function = 'SIN'; output_state = 'off' }
            }
        }
        foreach ($recipe in $recipes) {
            $mode = switch ($recipe.family) {
                'output-config' { 'output' }
                'output-control' { 'output' }
                'sync-configuration' { 'output' }
                'sync-control' { 'output' }
                default { $recipe.family }
            }
            if ($mode -ne 'inspection' -and $mode -notin $Modes) { continue }
            if ($channel -ne 1 -and -not $recipe.parity) { continue }
            $steps = $recipe.steps
            if ($recipe.family -eq 'sync-configuration') {
                $configurations = if ($channel -eq 1) {
                    'normal/normal', 'carrier/normal', 'normal/inverted'
                } else {
                    'carrier/inverted', 'normal/normal'
                }
                $steps = @(foreach ($configuration in $configurations) {
                    $syncMode, $polarity = $configuration.Split('/')
                    $step = New-Step @('configure-sync', '--source-channel', [string]$channel, '--mode', $syncMode, '--polarity', $polarity) @{} @{
                        source_channel = $channel; sync_mode = $syncMode; polarity = $polarity
                        sync_state = 'off'; readback_verified = $true
                    }
                    $step | Add-Member -NotePropertyName settings_expected -NotePropertyValue @{
                        command = 'readback-sync'; source_channel = $channel
                        settings = @{ sync_mode = $syncMode; polarity = $polarity; sync_state = 'off' }
                    }
                    $step
                })
            }
            [pscustomobject]@{
                name = "ch${channel}/$($recipe.name)"; family = $recipe.family
                channel = $channel; required = $true; steps = $steps
                observation = $recipe.observation; observation_required = $recipe.observation_required
                allow_output_on = $recipe.allow_output_on
                hold_seconds = $recipe.hold_seconds
            }
        }
    }
}

function Test-FullValidationPass {
    param([object[]]$Cases, [string[]]$RequiredNames)
    if (@($Cases | Where-Object { $_.status -ne 'PASS' }).Count -gt 0) { return $false }
    foreach ($name in $RequiredNames) {
        $matching = @($Cases | Where-Object { $_.name -ceq $name })
        if ($matching.Count -ne 1 -or $matching[0].status -cne 'PASS') { return $false }
    }
    return $true
}
