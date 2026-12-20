# Devir notu: kaldığımız yer (20 Aralık 2026)

Bu proje bir bulut oturumunda yazıldı. GitHub'a yüklenemediği için zip olarak taşındı.

## Bitenler
- 12 RSS kaynağı (AA, TRT, BBC Türkçe, DW, NTV, Habertürk, Hürriyet, Sözcü, CNN Türk, Euronews, Cumhuriyet, Milliyet), 5 dakikada bir tarama. Hepsi test edildi, çalışıyor.
- Doğrulama: aynı olay farklı cümlelerle anlatılsa da birleştiriliyor; en az 2 farklı yayıncı şartı var.
- Seçicilik: siyasi atışma, magazin, tıklama tuzağı filtreleri. Anlık gönderi için en az 3 yayıncı ve 80+ puan, Gemini "değer" puanı 7/10 ve üstü.
- Deprem: yalnızca AFAD (servisnet.afad.gov.tr). Türkiye'de 5,0+, yurtdışında 6,0+ paylaşılır.
- Karusel (1080x1350), deprem kartı, günlük özet Reels'i ve özel Reels (1080x1920, sade 2D animasyon).
- Kaynaklar görünümde gösterilmiyor (`show_sources: false`). Doğrulama arka planda yapılıyor.
- Azure seslendirme kodu hazır (ayda 480 bin karakter sınırı). Anahtar yoksa sessiz yer tutucu kullanılıyor.
- Instagram yayıncısı (graph.instagram.com) ve Telegram onay modu hazır, ama ikisi de henüz test edilmedi.
- GitHub Actions zamanlaması hazır: `.github/workflows/bot.yml`.

## Güncel durum (20 Aralık 2026, yerel oturum): önce burayı oku
- Kod GitHub'da, `GEMINI_API_KEY` ekli, Gemini API çalışıyor (`gemini-3.5-flash-lite`). Aşağıdaki 1. ve 2. madde bitti.
- `feat/tek-sayfa-ve-secim` dalı: tek görselli haber kartı, serbest lisanslı fotoğraf (`bot/photo.py`), 21 yayıncı / 34 akış,
  Türkiye'yi ilgilendiren dış haber kuralı, sıkı seçim, tarafsız dil kuralları, `preview` komutu. Yerel test geçti, `main`'e eklenmedi.
- Yerelde çalıştırma: `.venv\Scripts\python.exe tests\test_offline.py`

Sıradaki işler:
1. GitHub Actions'ta bu dalı seçip cmd=`preview` ile çalıştır; Gemini'nin puanını ve dilini incele, sonra `main`'e ekle.
2. Onay yolu: kullanıcının Telegram hesabı yok. Ya ücretsiz hesap açacak ya da başka yol kurulacak.
3. Instagram profesyonel hesap ve Meta uygulaması (aşağıda 3-4), `account_name` ayarı.
4. Açıklayıcı Reels: zor konuyu öncesi, sonrası ve Türkiye'ye etkisiyle, harita ve 2D animasyonla anlatmak. Sonra Azure sesi.

## Yapılacaklar (sırayla)
1. Bu klasörü GitHub'daki **hakliengin/haber-bot** deposuna gönder (depo Public, boş):
   `git remote add origin https://github.com/hakliengin/haber-bot && git push -u origin main`
2. Gemini API anahtarı: aistudio.google.com → Get API key. Anahtarı GitHub Secrets'a `GEMINI_API_KEY` adıyla ekle. Sohbete yapıştırma.
3. Instagram hesabını profesyonel hesaba çevir (İşletme ya da İçerik üreticisi).
4. Meta Developer uygulaması → Instagram API (Instagram ile giriş) → `IG_USER_ID` ve `IG_ACCESS_TOKEN` al.
5. Azure Speech (Free F0) → `AZURE_SPEECH_KEY` ve `AZURE_SPEECH_REGION` al.
6. Telegram @BotFather → `TELEGRAM_BOT_TOKEN` ve `TELEGRAM_CHAT_ID` al.
7. `config/settings.yaml` dosyasında `account_name` alanını gerçek Instagram kullanıcı adıyla değiştir.
8. Actions'ı elle çalıştır (`workflow_dispatch`, cmd=top), ardından onay modunda ilk gönderiyi dene.

## Açık konular
- Tema rengi: şimdilik koyu. Kullanıcı daha sonra 3–4 seçeneği yan yana görüp karar verecek.
- Instagram'ın raw.githubusercontent.com üzerinden mp4 kabul edip etmediği test edilmedi.
- Instagram erişim jetonu 60 günde bir yenilenmeli; bu henüz otomatik değil.
