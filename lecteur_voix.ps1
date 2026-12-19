# Lecteur de phrases pour guidage.py : le meme lecteur que say.ps1 (WPF MediaPlayer), mais lance une fois
# pour toute la seance. Une commande par ligne sur l'entree standard :
#   LOAD <chemin mp3>   ouvre la phrase a l'avance (lecture ensuite immediate)
#   PLAY <chemin mp3>   coupe la phrase en cours et joue celle-ci, sans attendre sa fin
#   STOP                coupe la phrase en cours
# Repond « PRET » au demarrage, puis « OK <commande> » ou « ERREUR <message> » a chaque ligne.
Add-Type -AssemblyName PresentationCore
$joueurs = @{}
$enCours = $null

function Ouvrir([string]$chemin) {
    if (-not $joueurs.ContainsKey($chemin)) {
        $p = New-Object System.Windows.Media.MediaPlayer
        $p.Open([Uri]$chemin)
        $n = 0
        while (-not $p.NaturalDuration.HasTimeSpan -and $n -lt 30) { Start-Sleep -Milliseconds 20; $n++ }
        $joueurs[$chemin] = $p
    }
    return $joueurs[$chemin]
}

[Console]::Out.WriteLine('PRET')
while ($null -ne ($ligne = [Console]::In.ReadLine())) {
    try {
        $cmd, $chemin = $ligne -split ' ', 2
        if ($cmd -eq 'STOP' -or $cmd -eq 'PLAY') {
            if ($enCours) { $enCours.Stop() }
        }
        if ($cmd -eq 'LOAD') { [void](Ouvrir $chemin) }
        elseif ($cmd -eq 'PLAY') {
            $enCours = Ouvrir $chemin
            $enCours.Position = [TimeSpan]::Zero
            $enCours.Play()
        }
        [Console]::Out.WriteLine("OK $cmd")
    } catch {
        [Console]::Out.WriteLine("ERREUR $($_.Exception.Message)")
    }
}
foreach ($p in $joueurs.Values) { $p.Close() }
