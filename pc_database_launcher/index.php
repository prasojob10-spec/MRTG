<?php
/**
 * Gateway XAMPP htdocs untuk Cacti MRTG Graph Checker
 * Membaca port dinamis yang dipilih otomatis oleh launcher.py (.active_port)
 * sehingga pengguna di jaringan cukup mengakses http://<IP_SERVER>/<nama_folder>
 * tanpa perlu menghafal nomor port.
 */
$portFile = __DIR__ . DIRECTORY_SEPARATOR . '.active_port';
$activePort = 0;

if (file_exists($portFile)) {
    $raw = trim((string) @file_get_contents($portFile));
    if (ctype_digit($raw)) {
        $activePort = (int) $raw;
    }
}

$isRunning = false;
if ($activePort > 0) {
    $conn = @fsockopen('127.0.0.1', $activePort, $errno, $errstr, 0.5);
    if (is_resource($conn)) {
        $isRunning = true;
        fclose($conn);
    }
}

// Ambil hostname / IP tanpa nomor port Apache
$hostHeader = $_SERVER['HTTP_HOST'] ?? ($_SERVER['SERVER_NAME'] ?? 'localhost');
$cleanHost = explode(':', $hostHeader)[0];
$targetUrl = "http://{$cleanHost}:{$activePort}";
?>
<!DOCTYPE html>
<html lang="id">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Cacti MRTG Graph Checker</title>
    <style>
        html, body {
            margin: 0;
            padding: 0;
            width: 100%;
            height: 100%;
            overflow: hidden;
            font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
            background: #f8fafc;
        }
        iframe {
            border: none;
            width: 100%;
            height: 100vh;
            display: block;
        }
        .offline-wrap {
            display: flex;
            align-items: center;
            justify-content: center;
            height: 100vh;
            padding: 24px;
            box-sizing: border-box;
        }
        .offline-card {
            max-width: 480px;
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 10px;
            padding: 28px 32px;
            box-shadow: 0 4px 16px rgba(15, 23, 42, 0.06);
            text-align: center;
        }
        .badge {
            display: inline-block;
            background: #fff7ed;
            color: #c2410c;
            border: 1px solid #fed7aa;
            font-size: 12px;
            font-weight: 600;
            padding: 4px 10px;
            border-radius: 999px;
            margin-bottom: 12px;
        }
        h2 {
            margin: 0 0 8px;
            color: #0f172a;
            font-size: 20px;
        }
        p {
            margin: 0 0 20px;
            color: #475569;
            font-size: 14px;
            line-height: 1.5;
        }
        .btn {
            display: inline-block;
            background: #0078d4;
            color: #ffffff;
            text-decoration: none;
            padding: 9px 18px;
            border-radius: 6px;
            font-size: 14px;
            font-weight: 500;
        }
    </style>
</head>
<body>
<?php if ($isRunning): ?>
    <iframe
        src="<?php echo htmlspecialchars($targetUrl, ENT_QUOTES, 'UTF-8'); ?>"
        allow="clipboard-read; clipboard-write; downloads"
        allowfullscreen>
    </iframe>
<?php else: ?>
    <div class="offline-wrap">
        <div class="offline-card">
            <span class="badge">Service Belum Aktif</span>
            <h2>Cacti MRTG Graph Checker</h2>
            <p>
                Service aplikasi belum dijalankan di PC Database.<br>
                Silakan jalankan <strong>Start_MRTG_GUI.bat</strong> pada PC Database, lalu muat ulang halaman ini.
            </p>
            <a class="btn" href="">Muat Ulang Halaman</a>
        </div>
    </div>
<?php endif; ?>
</body>
</html>
