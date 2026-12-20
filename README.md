# Haber Bot: Türkiye gündemi → Instagram (ücretsiz)

5 dakikada bir Türkiye'deki haber kaynaklarını tarar. **En az 2 farklı yayıncıda** geçen haberleri doğrulanmış sayar, önem puanı verir ve önemli olanları kendi temasıyla Instagram'a tek görsel olarak paylaşır (üstte başlık, altında kısa detay). Her sabah "Dün Türkiye'de neler oldu?" Reels'ini, çok önemli gelişmelerde de 1–2 dakikalık özel Reels'i seslendirmeli olarak hazırlar.

## Maliyet: 0 TL

| Parça | Araç | Ücretsiz sınır |
|---|---|---|
| Çalıştırma | GitHub Actions (herkese açık repo) | Sınırsız dakika |
| Tarama, doğrulama, puanlama | Python kuralları | Yapay zekâ yok, token harcamaz |
| Metin yazımı | Gemini (Google AI Studio) | Ücretsiz katman; paylaşım başına 1 çağrı, günlük özet tek çağrı |
| Seslendirme | Azure Speech F0 | Ayda 500 bin karakter (bot sayar, aşmaz) |
| Görsel / video | Pillow + FFmpeg | Yerel, ücretsiz |
| Paylaşım | Instagram resmi API | Yaklaşık 50 paylaşım / 24 saat |
| Onay | Telegram botu | Ücretsiz |

## Doğruluk kuralları (koda gömülü)
- Bir haber **en az 2 farklı yayıncıda** yoksa asla paylaşılmaz (`config/settings.yaml → verify.min_publishers`).
- Depremlerde yalnızca **AFAD** resmi verisi kullanılır.
- Yapay zekâya "yalnızca kaynaklardaki bilgiyi kullan, yorum ekleme, çelişeni yazma" kuralı verilir.
- Haber metni kopyalanmaz, yeniden yazılır; kaynaklar her gönderide belirtilir.
- **Onay modu** (`approval_mode: true`): her gönderi önce Telegram'a gelir. `/onay <kod>` yazarsan paylaşılır, `/red <kod>` yazarsan atılır.

## Komutlar
```bash
python main.py top            # şu an doğrulanmış önemli haberler (paylaşmaz)
python main.py run            # tara + hazırla + kuyruğu işle (5 dakikada bir çalışır)
python main.py daily          # günlük özet Reels'i
python main.py special        # çok önemli gelişme için özel Reels
python main.py demo           # internetsiz tasarım denemesi -> out/
python main.py check-sources  # hangi RSS kaynakları çalışıyor
```

## Kurulum adımları

### 1. Instagram hesabını profesyonele çevir (ücretsiz)
Instagram → Ayarlar → Hesap türü ve araçlar → **Profesyonel hesaba geç** → **İşletme** ya da **İçerik üreticisi**. Kategori olarak "Haber ve Medya Web Sitesi" seçilebilir.

### 2. Meta Developer uygulaması
1. developers.facebook.com → Uygulama oluştur → kullanım alanı: **Instagram API (Instagram ile giriş)**.
2. Instagram hesabını test kullanıcısı olarak ekle, `instagram_business_basic` ve `instagram_business_content_publish` izinlerini ver.
3. Uzun süreli erişim jetonunu (60 gün geçerli) ve Instagram kullanıcı kimliğini al.
   > Jeton 60 günde bir yenilenmeli. Bunu otomatikleştirmek bir sonraki adım.

### 3. Azure seslendirme
portal.azure.com → **Speech** kaynağı oluştur → fiyat katmanı **Free F0** → "Keys and Endpoint" sayfasından anahtarı ve bölgeyi (ör. `westeurope`) al.

### 4. Gemini anahtarı
aistudio.google.com → Get API key. Anahtar girilmezse haber değeri ölçülemediği için anlık haber gönderisi hazırlanmaz; deprem kartları ve günlük özet çalışmaya devam eder.

### 5. Telegram onay botu
Telegram'da @BotFather → `/newbot` → bot jetonu. Sonra kendi botuna bir mesaj at; `https://api.telegram.org/bot<JETON>/getUpdates` adresinde görünen `chat.id` senin sohbet kimliğin olur.

### 6. GitHub'a gizli anahtarları ekle
Repo → Settings → Secrets and variables → Actions → **New repository secret**:
`IG_USER_ID`, `IG_ACCESS_TOKEN`, `AZURE_SPEECH_KEY`, `AZURE_SPEECH_REGION`, `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`

Gizli anahtarlar repo herkese açık olsa bile görünmez.

### 7. Ayarlar
`config/settings.yaml` dosyasında `account_name` alanına kullanıcı adını yaz; renkleri, eşikleri ve günlük haber sayısını buradan değiştir.

## Bilinen sınırlar
- GitHub'ın 5 dakikalık zamanlaması bazen 5–15 dakika gecikir. Daha dakik çalışma gerekirse ücretsiz Oracle Cloud sunucusuna taşınabilir.
- Repoda 60 gün hiç hareket olmazsa GitHub zamanlamayı durdurur. Bot her paylaşımda `media` dalına yazdığı için bu normalde olmaz.
- RSS adresleri zamanla değişebilir. `check-sources` komutuyla kontrol et.
