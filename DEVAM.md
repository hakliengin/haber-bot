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

## Durum (21 Aralık 2026)
- Her şey `main` dalında ve GitHub'da çalışıyor; bilgisayar kapalı olabilir. `feat/tek-sayfa-ve-secim` aynı noktada.
- Çalışma düzeni: `bot.yml` komutu `loop` ~5,5 saat açık kalır (5 dk'da bir tarama, 08:00 sonrası günlük özet, 2 saatte bir
  özel Reels), bitince kendini yeniden başlatır. `quake.yml` deprem nöbetçisi AFAD'ı 30 sn'de bir kontrol eder, o da kendini
  yeniden başlatır. GitHub zamanlayıcısı güvenilmez olduğu için bu yol seçildi. Durdurmak için Actions'ta iş akışını kapat.
- Secrets: `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` var. Instagram anahtarları (`IG_USER_ID`,
  `IG_ACCESS_TOKEN`) yok. Azure yok; ses Gemini ile (`settings.yaml → tts.provider: gemini`, ses `Charon`).
- Telegram çalışıyor: kartlar ve onay istekleri kullanıcının telefonuna geliyor (`/onay ref`, `/red ref`).
- Seçim: her gerçek haber aday, Gemini önem puanı verir (`min_worth: 4`). Paylaşım: günde en fazla 8, en az 60 dk ara,
  00-07 arası yalnız son dakika (önem >= 9). Renkler: son dakika kırmızı, deprem sarı, gerisi beyaz.
- Günlük özet: sade, merak cümlesi yok, 3-12 haber, fotoğraf + yavaş yakınlaştırma + kelime kelime altyazı + hafif efekt.
- Test: `.venv\Scripts\python.exe tests\test_offline.py` ("TEST GEÇTİ"). Elle komut: Actions → haber-bot → Run workflow
  → cmd: `preview`, `test-card`, `check-tts`, `daily`, `telegram-id`.

## Sıradaki işler
- [ ] Instagram: hesap `lillia.shop` (işletme hesabı, 0 gönderi) haber sayfasına dönüşecek. Kullanıcı Facebook hesabı açtı
      ve Meta geliştirici kaydını bitirdi. Sırada: developers.facebook.com'da uygulama oluştur (Instagram API, Instagram
      girişi), lillia.shop'u bağla, `IG_USER_ID` ve `IG_ACCESS_TOKEN`'ı GitHub Secrets'a ekle. Jeton 60 günde bir yenilenmeli.
- [ ] Sayfa adı ve logo: kullanıcının tasarım örneğinde "NBT" yazıyor, onaylanmadı. `settings.yaml → account_name`.
- [ ] Gemini sesinin son denemesini kullanıcı dinleyecek (talimat okuma sorunu düzeltildi).
- [ ] Açıklayıcı Reels (1-2 dk, tek konu, 2D animasyon/harita, basit dil): örnek Akdeniz toplantısında Türkiye'nin dışarıda
      kalması, Avrupa'nın Türkiye'deki araba üretimini desteklememesi.
- [ ] Obsidian "ikinci beyin" kurulumu (kullanıcı istedi, sonraya).
