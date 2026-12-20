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
- Şehit haberlerinin hepsi, milli konular, son dakika, ölümlü kaza ve dikkat çeken cinayetler paylaşılır. Yalnızca "ne alaka" dedirtecek haber elenir. Türkiye'yi ilgilendiren dış gelişmeler önemli.
- Dil tam tarafsız: ne iktidara yakın ne karşıt. Kurallar `writer.py` içindeki `RULES`, `WORTH`, `STYLE`.
- Fotoğraf yalnızca Wikimedia Commons'tan (serbest lisans). Haber sitelerinden fotoğraf alınmaz. Bundle'dan veri çekilmez.
- `approval_mode: true` kalacak. Kullanıcı açıkça istemeden kapatma, Instagram'a hiçbir şey paylaşma.
- API anahtarı isteme, dosyaya ya da sohbete yazma. Anahtarlar yalnızca GitHub Secrets'ta.
- `main` dalına ekleme, dal silme ve force push için önce kullanıcıya sor.

## Durum
- Çalışılan dal: `feat/tek-sayfa-ve-secim`. Yukarıdaki özelliklerin hepsi burada, `main`'de eski tasarım var.
- `GEMINI_API_KEY` GitHub Secrets'ta. Ücretsiz model ara sıra 503 (yoğunluk) verir; yedek modeller eklendi (`settings.yaml → llm`).
- Instagram, Telegram ve Azure bağlı değil. Bot bu yüzden hiçbir şey paylaşamaz.
- Test: `.venv\Scripts\python.exe tests\test_offline.py` ("TEST GEÇTİ" yazmalı). Değişiklikten sonra mutlaka çalıştır.
- Gemini denemesi: GitHub → Actions → haber-bot → İş akışını çalıştır → dal `feat/tek-sayfa-ve-secim`, komut `preview`. Paylaşım yapmaz.

## Görevler (sırayla, her seferinde bir tane)
- [ ] 1. Son `preview` çıktısını kullanıcıyla incele. 503 hâlâ sonucu engelliyor mu, dil tarafsız mı? Gerekirse yalnızca `writer.py` kurallarını düzelt.
- [ ] 2. Paylaşım sıklığı: kullanıcıya sor (öneri: günde en fazla 10, arada en az 60 dakika), `settings.yaml → publish` içinde değiştir.
- [ ] 3. Kullanıcı onaylarsa dalı `main`'e ekle.
- [ ] 4. Kullanıcı yapacak: Instagram'ı profesyonel hesaba çevirmek. Sonra `settings.yaml → account_name` alanına kullanıcı adını yaz.
- [ ] 5. Meta uygulaması: README'deki 2. adımı kullanıcıya adım adım anlat. Anahtarları GitHub Secrets'a kullanıcı girer.

## Claude'a bırak (büyük işler)
- Onay yolu: kullanıcının Telegram hesabı yok. Seçenekler: ücretsiz Telegram hesabı ya da başka bir onay yöntemi.
- Açıklayıcı Reels: zor konuyu öncesi, sonrası ve Türkiye'ye etkisiyle, harita ve 2D animasyonla 1-2 dakikada anlatmak.
- Günlük yaklaşık 1 dakikalık özet Reels'inin denenmesi ve Azure seslendirme.
- Instagram erişim jetonunun 60 günde bir otomatik yenilenmesi; Instagram'ın raw.githubusercontent.com'dan mp4 kabul edip etmediği.
- Tasarım: @bpthaber temizliğinde ama özgün; tema rengini kullanıcı 3-4 seçenek görüp seçecek.
