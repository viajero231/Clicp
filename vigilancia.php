<?php
// ============================================================
//  VIGILANCIA AUTOMÁTICA 24/7 — Cortes Live YouTube
//  Este script corre EN TU HOSTING, aunque cierres la página.
//  Solo tienes que ponerlo en un Cron Job cada 12 minutos:
//      php /ruta/a/tu/public_html/vigilancia.php
//  Revisa si el live está activo y deja registro en vigilancia.log
//  Si tu hosting tiene yt-dlp y ffmpeg, además guarda el tramo
//  reciente en assets/cortes/ listo para descargar desde la web.
// ============================================================

$LIVE_URL   = 'https://www.youtube.com/live/Dxi1CRQMQZo';
$VIDEO_ID   = 'Dxi1CRQMQZo';
$BASE       = __DIR__;
$LOG        = $BASE . '/vigilancia.log';
$CORTES_DIR = $BASE . '/assets/cortes';
$ESTADO     = $BASE . '/vigilancia-estado.json';

function registrar($msg) {
    global $LOG;
    file_put_contents($LOG, '[' . date('Y-m-d H:i:s') . '] ' . $msg . PHP_EOL, FILE_APPEND);
}

// 1) ¿El live está activo? (consulta pública de YouTube, sin clave)
$ctx = stream_context_create(['http' => ['timeout' => 15, 'header' => "User-Agent: Mozilla/5.0\r\n"]]);
$html = @file_get_contents('https://www.youtube.com/watch?v=' . $VIDEO_ID, false, $ctx);
$enVivo = $html && (strpos($html, '"isLive":true') !== false || strpos($html, '"isLiveNow":true') !== false);

$estado = file_exists($ESTADO) ? json_decode(file_get_contents($ESTADO), true) : [];
$estado['ultima_revision'] = date('c');
$estado['en_vivo'] = $enVivo;
file_put_contents($ESTADO, json_encode($estado, JSON_PRETTY_PRINT));

if (!$enVivo) {
    registrar('Live no activo. Nada que cortar.');
    exit;
}
registrar('Live ACTIVO. Revisando tramo reciente...');

// 2) Si el hosting tiene yt-dlp + ffmpeg, guarda el tramo reciente como corte
$ytdlp  = trim((string)@shell_exec('command -v yt-dlp'));
$ffmpeg = trim((string)@shell_exec('command -v ffmpeg'));
if ($ytdlp && $ffmpeg) {
    if (!is_dir($CORTES_DIR)) mkdir($CORTES_DIR, 0775, true);
    $nombre = 'corte-auto-' . date('Ymd-His');
    $crudo  = $CORTES_DIR . '/' . $nombre . '-raw.mp4';
    $final  = $CORTES_DIR . '/' . $nombre . '.mp4';
    // Baja los últimos ~40 segundos del live
    shell_exec(escapeshellcmd($ytdlp) . ' --live-from-start=false --download-sections "*0-40" -f "bv*[height<=720]+ba/b" --merge-output-format mp4 -o ' . escapeshellarg($crudo) . ' ' . escapeshellarg($LIVE_URL) . ' 2>&1');
    if (file_exists($crudo)) {
        // Vertical 720x1280 con fondo borroso, como tus cortes
        shell_exec(escapeshellcmd($ffmpeg) . ' -y -i ' . escapeshellarg($crudo) .
            ' -filter_complex "[0:v]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,boxblur=20:5[bg];[0:v]scale=720:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2" -c:a aac ' .
            escapeshellarg($final) . ' 2>&1');
        @unlink($crudo);
        registrar('Corte guardado: assets/cortes/' . $nombre . '.mp4');
    } else {
        registrar('No se pudo bajar el tramo (yt-dlp no devolvió archivo).');
    }
} else {
    registrar('Live activo, pero este hosting no tiene yt-dlp/ffmpeg: no puede cortar solo. SUSANA sigue cortando cada 12 min y te manda el corte al chat.');
}
