# Ecoute de mots-cles en francais (reconnaissance Windows hors ligne).
# Ecrit une ligne "mot|confiance" par mot reconnu. Les mots sont passes par -Mots "a;b;c".
param([string]$Mots = "OK", [int]$Secondes = 0)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$out = New-Object System.IO.StreamWriter([Console]::OpenStandardOutput(), (New-Object System.Text.UTF8Encoding($false)))
$out.AutoFlush = $true
$c = [Globalization.CultureInfo]::GetCultureInfo('fr-FR')
$r = New-Object System.Speech.Recognition.SpeechRecognitionEngine($c)
$liste = [string[]]($Mots -split ';')
$ch = New-Object System.Speech.Recognition.Choices -ArgumentList (,$liste)
$gb = New-Object System.Speech.Recognition.GrammarBuilder
$gb.Culture = $c
$gb.Append($ch)
$r.LoadGrammar((New-Object System.Speech.Recognition.Grammar($gb)))
$r.SetInputToDefaultAudioDevice()
$out.WriteLine("PRET")
$fin = if ($Secondes -gt 0) { (Get-Date).AddSeconds($Secondes) } else { [datetime]::MaxValue }
while ((Get-Date) -lt $fin) {
    $res = $r.Recognize([TimeSpan]::FromSeconds(2))
    if ($res) { $out.WriteLine(("{0}|{1}" -f $res.Text, $res.Confidence.ToString('0.00', [Globalization.CultureInfo]::InvariantCulture))) }
}
