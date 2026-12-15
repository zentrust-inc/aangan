> Draft: needs review by a native Nepali speaker.

# यो कम्प्युटर सुरक्षित राख्ने: क्लिनिकको जाँचसूची

यो पाना छाप्नुहोस्। हरेक काम सकिएपछि चिनो लगाएर मिति लेख्नुहोस्। पहिलो वास्तविक बिरामी अघि भाग क का सबै काम गर्नुहोस्।
भाग ग हरेक महिना गर्नुहोस्।

English: [Protect this PC](protect-this-pc.en.md)

क्लिनिक: ______________________ कम्प्युटर: ______________________ गर्ने व्यक्ति: ______________________

किन: अभिलेख (`register.db`) यो कम्प्युटरमा सादा फाइल हो। Aangan को साइन-इनले एप चलाउन रोक्छ, फाइलमा ताला लगाउँदैन।
फाइललाई Windows को डिस्क गुप्तिकरण (encryption) र फोल्डरको अनुमतिले जोगाउँछ। ती नभए कम्प्युटर वा डिस्क लैजाने जोकोहीले
सबै अभिलेख पढ्न सक्छ।

## क. पहिलो वास्तविक बिरामी अघि

**१. डिस्क गुप्तिकरण**

- [ ] **Windows 11:** Settings → Privacy & security → **Device encryption** (वा **BitLocker drive encryption**) → On।
  **Windows 10:** Settings → Update & Security → **Device encryption** → On।
  **Windows Pro, Enterprise वा Education:** Control Panel → System and Security → **BitLocker Drive Encryption** →
  C: ड्राइभमा **Turn on BitLocker**।
- [ ] जाँच: Command Prompt लाई administrator भएर खोल्नुहोस् र `manage-bde -status C:` चलाउनुहोस्। **Protection On**
  देखिनुपर्छ।
- [ ] BitLocker को रिकभरी कुञ्जी छापेर घरमा राखियो, क्लिनिकमा होइन।
- [ ] कम्प्युटरमा Windows Home छ र Device encryption छैन भने यहाँ लेख्नुहोस्: **यो क्लिनिकमा कमी (gap) छ**, र त्यो
  भएको कम्प्युटर वा अपग्रेडको योजना। ______________________

**२. कम्प्युटर कसले चलाउँछ**

- [ ] यो कम्प्युटरका हरेक Windows खातामा पासवर्ड छ।
- [ ] केही मिनेट नचलाए स्क्रिन आफैँ लक हुन्छ (Settings → Accounts → Sign-in options, र Power & sleep)।
- [ ] सबैलाई थाहा छ: उठेर जाँदा **Windows key + L** थिचे कम्प्युटर लक हुन्छ।
- [ ] हरेक व्यक्तिको आफ्नै Aangan खाता र पिन छ। कसैले पिन साझा गर्दैन।
- [ ] मालिकले दुई चरणको प्रमाणीकरण खोल्नुभयो (Account → **Set up two-step sign-in**)।

**३. डाटा फोल्डर (`data_dir`, पूर्वनिर्धारित `C:\Aangan\Register`)**

- [ ] डाटा फोल्डर OneDrive, Dropbox, Google Drive वा iCloud भित्र **छैन**।
- [ ] क्लिनिकको Windows खाताले (र Administrators र SYSTEM ले) मात्र खोल्न सक्छ। यी दुईमध्ये एउटा:
  - फोल्डरमा दायाँ-क्लिक → **Properties** → **Security** → **Advanced** → **Disable inheritance** →
    **Convert inherited permissions** → **Users** र **Authenticated Users** हटाउनुहोस् → **OK**; वा
  - क्लिनिकको Windows खाताले साइन-इन गरेर Command Prompt मा:
    `icacls "C:\Aangan\Register" /inheritance:r /grant:r "%USERNAME%:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F"`
- [ ] जाँच: `icacls "C:\Aangan\Register"` ले क्लिनिकको खाता, SYSTEM र Administrators मात्र देखाउँछ।

**४. मुख्य फाइलहरू कहाँ छन्**

यी फाइल डाटा फोल्डरमा छन्। यही कम्प्युटरमा रहन्छन्। Google Drive, OneDrive, Dropbox, इमेल, WhatsApp, च्याट, GitHub
issue वा कुनै AI मा **कहिल्यै** राखिँदैनन्।

| फाइल | के हो |
|---|---|
| `register.db` | अभिलेख: सबै बिरामी र भेट |
| `documents\` | कागजातका फोटो र PDF |
| `backups\` | अभिलेख र कागजातको दैनिक सादा कपी |
| `clinic-key.json` | Sync प्रतिलिपिमा ताला लगाउने क्लिनिकको कुञ्जी |
| `google-token.json` | क्लिनिकको Google Drive मा Aangan को पहुँच |
| `google-client.json` | क्लिनिकको Google साइन-इन फाइल |
| `mirror-manifest*.json` | Sync ले के पठायो भन्ने Aangan को अभिलेख |
| `aangan.log` | सहयोगका लागि Aangan का सन्देश |

`config.ini` एप फोल्डरमा छ। त्यसमा कुञ्जी होइन, सेटिङ मात्र छ, तर त्यो पनि यही कम्प्युटरमा रहन्छ।

- [ ] **रिकभरी कुञ्जी** (Sync → **Show and print the recovery key**) छापेर **घरमा** राखियो।
- [ ] **दुई चरणका रिकभरी कोड** छापेर घरमा राखिए।
- [ ] कसैको फोनमा यी दुवैको फोटो छैन।

**५. गुप्तिकरण गरिएको USB मा ब्याकअप**

- [ ] USB गुप्तिकरण गरियो: File Explorer मा दायाँ-क्लिक → **Turn on BitLocker** (Windows Pro, Enterprise वा
  Education चाहिन्छ; Windows Home ले यस्तो ड्राइभ खोल्न सक्छ तर बनाउन सक्दैन), वा आफ्नै हार्डवेयर गुप्तिकरण र पिन भएको USB।
- [ ] `config.ini` को `backup_dir` त्यसैको फोल्डरमा छ, जस्तै `E:\AanganBackup`। क्लाउड फोल्डर होइन।
- [ ] **Sync** पानामा त्यो फोल्डर सहित "Extra backup copy: each day to …" देखिन्छ।
- [ ] Aangan खुला रहँदा USB जोडिएको हुन्छ, हरेक दिन उही ड्राइभ अक्षरमा।
- [ ] अर्को गुप्तिकरण गरिएको USB घरमा राखिन्छ, र हरेक हप्ता दुवै साटिन्छन्।

USB को कपीमा **Aangan को ताला छैन**। कुनै कुञ्जी बिना रिस्टोर गर्न मिल्ने सादा अभिलेख हो। ड्राइभको आफ्नै गुप्तिकरण नै
त्यसको एक मात्र ताला हो।

**६. Sync (प्रयोग गरिन्छ भने)**

- [ ] Sync क्लिनिककै Google खाता (वा क्लिनिकको आफ्नै फोल्डर) मा जान्छ, कसैको निजी खातामा होइन।
- [ ] मालिकले Pilot drill को रिपोर्ट पढ्नुभयो।

## ख. हरेक दिन

- [ ] दिनभर Aangan खुला थियो, त्यसैले दैनिक ब्याकअप चल्यो।
- [ ] बन्द गर्नुअघि: **Sync now** (Sync प्रयोग गरिन्छ भने)।
- [ ] क्लिनिक बन्द हुँदा कम्प्युटर लक वा बन्द गरियो।

## ग. हरेक महिना

- [ ] **Sync** पानामा हालैको **Last good local backup** र **Last good cloud copy** देखिन्छ।
- [ ] [सेटअप गाइड](setup-guide.ne.md) को भाग १० अनुसार रिस्टोर अभ्यास भयो, अर्को कम्प्युटर वा छुट्टै Windows खातामा।
  पछि अभ्यासको फोल्डर मेटाइयो।
- [ ] काम छोडेका व्यक्तिका खाता बन्द गरिए (Account → उनको खाता → **Disable account** → **Save account**)।
- [ ] मालिकले अडिट ट्रेल (Account → **Audit trail**) हेर्नुभयो।

| महिना | रिस्टोर अभ्यास: मिति, USB वा क्लाउड, नतिजा | हस्ताक्षर |
|---|---|---|
| | | |
| | | |
| | | |

## घ. कसलाई फोन गर्ने

सहयोग: [support name / WhatsApp / email] ______________________

के पठाउने, र के कहिल्यै नपठाउने: [केही बिग्रियो भने](when-something-goes-wrong.ne.md)।
