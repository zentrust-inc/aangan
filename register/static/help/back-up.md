---
id: back-up
title_ne: ब्याकअप बनाउने (मालिक मात्र)
title_en: Make a backup (owner only)
roles: owner
screens: account, sync
order: 7
nepali_review: pending
---

## नेपाली

कम्प्युटर बिग्रियो भने पनि अभिलेख नहराओस् भनेर।

1. माथि दायाँ आफ्नो नाममा थिच्नुहोस्।
2. **Backup** मा **Back up now** थिच्नुहोस्।
3. "Backup saved in the clinic’s backups folder." देखिएपछि ब्याकअप बन्यो।
4. Google Drive जोडिएको छ भने माथिको **Sync** मा गएर **Sync now** थिच्नुहोस्। यसले तालाबन्द प्रतिलिपि क्लिनिककै Drive मा पठाउँछ।
5. **Sync** पानामा **Last good local backup** र **Last good cloud copy** को मिति हेर्नुहोस्।

रिकभरी की (recovery key) कम्प्युटरबाट टाढा सुरक्षित ठाउँमा राख्नुहोस्। की हरायो भने क्लाउडको प्रतिलिपि खोल्न सकिँदैन।

config.ini मा अर्को ब्याकअप फोल्डर (backup_dir) राखिएको छ भने **Sync** पानाले त्यो प्रतिलिपि कहाँ जान्छ भनेर देखाउँछ। त्यो प्रतिलिपि तालाबन्द छैन, क्लिनिकमै राखिने डिस्कका लागि हो। क्लाउडसँग सिङ्क हुने फोल्डर भए Aangan ले त्यहाँ केही लेख्दैन; तालाबन्द प्रतिलिपि Sync बाट जान्छ।

## English

So the register is not lost even if the PC breaks.

1. Click your own name at the top right.
2. Under **Backup**, click **Back up now**.
3. When "Backup saved in the clinic’s backups folder." appears, the backup is made.
4. If Google Drive is connected, open **Sync** at the top and click **Sync now**. This sends a locked copy to the clinic's own Drive.
5. On the **Sync** page, check the dates beside **Last good local backup** and **Last good cloud copy**.

Keep the recovery key in a safe place away from the PC. Without the key, the cloud copy cannot be opened.

If config.ini sets an extra backup folder (backup_dir), the **Sync** page shows where that copy goes. That copy is not locked; it is for a disk kept at the clinic. If the folder is one a cloud app syncs, Aangan writes nothing there; the locked copy goes through Sync.
