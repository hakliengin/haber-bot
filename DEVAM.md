# Devir notu (20 Aralık 2026)

Bu dosyayı okuyan yapay zekâ: kullanıcı yazılımcı değil, onunla kısa ve sade Türkçe konuş.
Kullanım limiti çok kısıtlı: tüm projeyi tarama, yalnızca görevde adı geçen dosyaları aç, **her seferinde tek görev yap**,
bitince "Görevler" listesinde işaretle ve dur.

## Proje
Türkiye haberlerini tarayıp Instagram'a hazırlayan ücretsiz bot. GitHub Actions'ta çalışır: hakliengin/haber-bot (herkese açık).
Akış: `bot/scan.py` (RSS, doğrulama, puan) → `bot/writer.py` (Gemini metin ve değer puanı) → `bot/photo.py` (serbest lisanslı
fotoğraf) → `bot/design.py` (kart) → `bot/publish.py` (onay, Instagram). Komutlar `main.py` içinde, ayarlar `config/` altında.

## Değişmez kurallar
- Tamamen ücretsiz kalacak. Görselde haber kaynağı yazılmaz.
- Haber TEK görselde: üstte başlık, altında 1-2 cümle. Uzun detay (öncesi, sonrası) gönderi açıklamasında.
- İlk gönderileri kullanıcı görüp onaylar; otomatik paylaşıma ancak kullanıcı açıkça isteyince geçilir.
- Ücretsiz Gemini limiti gönderi ve Reels arasında paylaşılır: `max_ai_per_day`, `max_ai_per_run`.
- Her gerçek haber paylaşılabilir (siyaset, vefat, spor, kayıp, cinayet, ekonomi, dünya); Gemini yalnızca önem sırası verir. Başlık sonucu söyler: 'Asgari ücret net ... lira oldu'.
- Dil tam tarafsız: ne iktidara yakın ne karşıt. Kurallar `writer.py` içindeki `RULES`, `WORTH`, `STYLE`.
- Fotoğraf yalnızca Wikimedia Commons'tan (serbest lisans). Haber sitelerinden fotoğraf alınmaz. Bundle'dan veri çekilmez.
- `approval_mode: true` kalacak. Kullanıcı açıkça istemeden kapatma, Instagram'a hiçbir şey paylaşma.
- API anahtarı isteme, dosyaya ya da sohbete yazma. Anahtarlar yalnızca GitHub Secrets'ta.
- `main` dalına ekleme, dal silme ve force push için önce kullanıcıya sor.

## Durum (21 Aralık 2026, sabah)
- Her şey `main` dalında ve GitHub'da çalışıyor; bilgisayar kapalı olabilir. `feat/tek-sayfa-ve-secim` aynı noktada.
- Sayfa: **Haber Var**, Instagram `@habervar.tr` (eski lillia.shop; `@habervar` alınamadı). Profil adı 14 gün
  değiştirilemez. Logo: koyu zemin (#0A0D14) üstüne beyaz büyük harf "HABER VAR" → `assets/brand/logo.png`, yüklendi.
- Çalışma düzeni: `bot.yml` komutu `loop` ~5,5 saat açık kalır (tarama `loop.scan_seconds`=120 sn, 08:00 sonrası
  günlük özet, 2 saatte bir özel Reels), bitince kendini yeniden başlatır. `quake.yml` deprem nöbetçisi AFAD'ı 30 sn'de
  bir kontrol eder. Bir iş akışı başlatıldığı andaki kodla çalışır: kod değişince yeni kod ancak sonraki turda devreye
  girer (acilse eski koşuyu iptal edip Actions → Run workflow ile yenisini başlat).
- Secrets: `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`. Instagram anahtarları yok. Ses: Gemini `Charon`.
- Telegram: onay istekleri geliyor. Yeni biçim tek dokunuşla `/onay_ref` ve `/red_ref` (eski biçim `/onay ref` de geçerli).
- Seçim: her gerçek haber aday, Gemini önem puanı verir (`min_worth: 4`). Paylaşım: günde en fazla 8, en az 60 dk ara,
  00-07 arası yalnız son dakika. Bu yüzden onay istekleri de saatte en fazla ~1 gelir. Renkler: son dakika kırmızı, deprem
  sarı, gerisi beyaz.
- Test: `.venv\Scripts\python.exe tests\test_offline.py` ("TEST GEÇTİ"). Elle komut: Actions → haber-bot → Run workflow
  → cmd: `preview`, `test-card`, `check-tts`, `daily`, `telegram-id`.
- Kurallar ve konsept: `docs/konsept.md`, `docs/kural-once-sor.md` (Claude hafızasının kopyası).

## Sıradaki işler
- [ ] Kullanıcı: ilk Ukrayna haberi geldi, Türkiye gündeminden seçilmesini bekliyor ve 5 dakikada tek haber az geldi.
      Seçimi Türkiye ağırlıklı yap; onay döneminde daha fazla aday göstermeyi konuş (paylaşım sınırı ayrı kalsın).
- [ ] Günlük özet Reels'i 21 Aralık sabahı Telegram'a geldi mi, kullanıcıyla kontrol et.
- [ ] Instagram: Meta'da `haber-bot` uygulaması açıldı (ID 1644619230244271, Instagram API kullanım durumu ekli).
      Sırada: "Haber Var" adıyla yeni işletme portföyü aç (kullanıcıya sor; mevcut "Şirincix Bebek" portföyünü kullanma),
      uygulamaya bağla, @habervar.tr'yi bağla, `IG_USER_ID` ve `IG_ACCESS_TOKEN`'ı GitHub Secrets'a ekle (60 günde yenile).
- [ ] X (Twitter) hesabı: Instagram oturduktan sonra; ücretsiz API sınırını o gün kontrol et.
- [ ] Açıklayıcı Reels (1-2 dk, tek konu, 2D animasyon/harita, basit dil).
- [ ] Obsidian "ikinci beyin" kurulumu (sonraya).
- [ ] ÖNEMLİ: Özet videosunda efektler kapalıyken bile haber geçişlerinde ve başta "çıt/cızırtı" duyuldu. Sebep efekt değil, Gemini sesinin kendisi. RIFF başlığı atma + adeclick eklendi (doğrulanmadı). GEMINI_API_KEY ile yerelde `check-tts`/kısa render yapıp dinle ve kesin çöz.
