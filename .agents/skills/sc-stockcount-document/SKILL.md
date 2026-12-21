---
name: sc-stockcount-document
description: เดินโฟลวนับสต๊อกครบตั้งแต่ปิดผลัดและ Morning, ออก Excel/PDF ด้วยแม่แบบ 005, ตรวจทะเบียนและรูปแบบ, ถอด PDF ผลนับกลับ Excel และบันทึกใบยังไม่อนุมัติ
---

# ใบนับสต๊อกใน Edit Chavit

อ่าน [คู่มือเดินงานและแม่แบบ 005](references/COUNT-RUNBOOK-TH.md) ทุกครั้งที่ออกใบนับหรือส่งผลนับ ใช้ไฟล์และเครื่องมือในแพ็กสกิลนี้บน Cloud ได้โดยตรง ไม่ต้องเปิดเครื่อง SCProductDev

## ออกใบนับตั้งต้นหรือเก็บตกด้วยแม่แบบ 005

1. ยืนยันวันตัดยอดและสาขา/คลังจาก Store Close และ Morning ตามโฟลวด้านล่าง ใช้ `scripts/catalogue_flow.py --branch 003 --run <เลขรอบ> reference review-dir` ดึง snapshot และหลักฐานประเภทจากใบนับที่เคยรับรองของ 001/003/004/005 ใน StockDay รหัสสินค้า บาร์โค้ด หน่วย และหมวดตรงกันและประเภทไม่ขัดกันให้ใช้ค่าเดิมทันที ส่งเฉพาะรายการใหม่/ขัดกัน และหมวดที่ต้องทวนรวมครั้งเดียว (รวมยอดบวกและลบทั้งหมด) ให้ผู้ใช้รับรองหรืออนุญาตให้เว้น ก่อนตรึง catalogue
2. ใช้ `scripts/catalogue_flow.py --branch 003 --run <เลขรอบ> preflight preflight.json` ตรวจทะเบียนครบทั้ง snapshot ผ่าน POS1 ด้วยคิวชนิด catalogue ซึ่งใช้ Preview ของตัวบันทึกและไม่มีสิทธิ์ Apply ตรวจทุกช่อง S/M/L รวมสินค้ายอดศูนย์และนอกใบ หน่วย คุมสต๊อก serial ราคา ต้นทุน และรหัสสต๊อก เก็บ jobId และผลครบจำนวน ถ้าติดทะเบียน ให้รายงาน SKU/บาร์โค้ด/เหตุผลหรือใช้ `scripts/catalogue_preflight.py` ให้ผู้มีสิทธิ์อ่าน Ada คืนรายละเอียด แก้ทะเบียนตามที่ผู้ใช้รับรองแล้วส่ง **catalogue-preflight ใหม่บน snapshot เดิม** หากคู่ SKU/บาร์โค้ด/หน่วย/F ยังตรงกัน หลังผู้ใช้รับรองรายการที่ค้างและ preflight ผ่าน ใช้ `catalogue_flow.py --branch 003 --run <เลขรอบ> confirm --job-id <preflightJobId> approved.json effective.json` (approved.json เป็น array ครบทุกรายการ, subtype ว่างเฉพาะที่อนุมัติ) ดึง effective snapshot และ Excel native ใหม่ทั้งสามหมวดหลัง confirm เก็บ native สำหรับ SHA และส่งผลนับกลับ ห้ามสร้างคิว Count Preview จากยอดจำลองก่อน confirm-catalog เพราะคิวผลนับจริงจะตรึง catalogue
3. ใช้ `scripts/count_workbook.py issue` กับ `assets/count-005.xlsx` (แม่แบบว่างจริง) จัดประเภทเดียวกันให้ติดกันก่อนเรียง ก–ฮ แล้ว A–Z ภายในประเภท ตัดคำนำหน้าหมวดเฉพาะในการเรียง รักษาคีย์ SKU/บาร์โค้ด/หน่วย/F ทุกแถว ใช้ Browallia New ขนาดคอลัมน์และความสูงแถวตามแม่แบบ กรอบหนา H หัวสองแถวซ้ำบนกระดาษ A4 แนวตั้ง และ freeze A3 เท่านั้น ช่อง H–K ว่างทั้งหมด
4. ใช้ `python scripts/count_workbook.py check --category <ชื่อหมวด> issued.xlsx` ตรวจ Excel ฉบับจริงกับแม่แบบ 005 (คำสั่ง issue ตรวจให้แล้ว) แล้ว Export PDF ด้วย `python scripts/render_count_pdf.py issued.xlsx issued.pdf` บน Cloud เครื่องมือเลือกฟอนต์ที่ผู้ใช้รับรองและตรวจผล PDF ก่อนส่งออก ตรวจซ้ำด้วย `python scripts/check_print.py --pdf-font "<ฟอนต์ PDF>" issued.xlsx <ชื่อหมวด> issued.pdf` รวมจำนวนหน้า SKU บาร์โค้ด F ชื่อ หน่วย ประเภท ตำแหน่งคอลัมน์ กรอบ H ฟอนต์ และหัวซ้ำสำหรับ PDF ที่ปรับด้วย Noto Looped Thai ตรวจเปิดภาพจริงรวมข้อความท้ายใบก่อนส่ง ถ้าขาดฟอนต์หรือเครื่องมือให้ระบุข้อจำกัดแทนการรับรองว่าตรงต้นแบบ
5. เก็บ Excel ฉบับแจกบน StockDay ด้วย `scripts/review-scanned-count.py publish` หลังตรวจ PDF ผ่าน เพื่อให้ถอดผลนับจาก PDF ภายหลังได้ด้วยฉบับแจกและ SHA ที่ตรงกัน เมื่อผู้ใช้ส่งผลนับที่ตรวจแล้วให้ใช้ `scripts/count_workbook.py stage` ผูก Excel ฉบับแจก, native เดิม และผลนับตรวจแล้ว เพื่อคืนชื่อหัวตามสัญญา API ระหว่างส่ง Preview

คำสั่งและตัวอย่างฉบับเต็มอยู่ในคู่มือ พร้อมกฎคำนำหน้าหมวด ข้อเสนอที่ต้องรับรอง การคัดรายการเก็บตก และหลักฐานก่อนส่งใบจริง

### ทดสอบรูปแบบระหว่างวัน

ถ้าผู้ใช้สั่งทดสอบเฉพาะรูปแบบอนุญาตใช้ snapshot ที่ทราบวันตัดเพื่อสร้างตัวอย่าง `count_workbook.py issue --layout-test` ซึ่งระบุ `[TEST]` บนหัวเรื่อง ยกเว้นแถวที่ยังรอตรวจจาก effective snapshot ได้และรายงานจำนวนประเภทย่อยว่างโดยไม่ถือว่ารับรองแล้ว ตัวอย่างต้องตรวจ SKU/บาร์โค้ด/หน่วย/F/หน้า PDF ตามเดิม ห้าม archive, แจกพนักงาน, stage หรือส่งเข้าคิว Ada เป็นงานจริง

ตรวจเครื่องมือ Cloud ด้วย `python -c "import openpyxl, pymupdf"`, `node --version`, `soffice --version`, `pdftotext -v`, `pdffonts -v` และ `fc-match -f '%{family}' 'Browallia New'` ก่อนออก PDF. ผู้ใช้รับรองวันที่ 21 ธ.ค. 2569 ให้ PDF บน Cloud ใช้ Noto Looped Thai เมื่อขนาดคอลัมน์ กรอบ H การแบ่งหน้า และข้อมูลตรงแม่แบบ 005 ส่วน Excel ยังคง Browallia New. ตรวจฟอนต์จริงด้วย `check_print.py --pdf-font "Noto Looped Thai"` และตรวจผลพิมพ์ก่อนแจกทุกครั้ง

## ออกใบนับเก็บตกสำหรับวันถัดไป

1. ยืนยันสาขา คลัง หมวด และวันนับ ใช้รอบปิดร้านล่าสุดก่อนวันนับ ยืนยันว่าปิดผลัดครบทุกเครื่องที่เกี่ยวข้องและประมวลผลรวมสำเร็จ จากนั้นใช้ Morning Full Sync ที่เริ่มหลังประมวลผลรวมและขึ้น `branch_stock: APPLIED` สำหรับวันธุรกิจนั้น
2. ดึง snapshot จาก StockDay ที่ตรงสาขา คลัง และเลขรอบ Morning ดังกล่าว ใช้ผลนับเดิมคัดรายการที่นับแล้วออกและแยกรายการที่ยังรอตรวจผลนับ จับคู่รายการเก็บตกกับยอดล่าสุดด้วยรหัสสินค้า บาร์โค้ด และหน่วย แล้วใช้ยอดจาก snapshot รอบนี้ในคอลัมน์ F พักการออกใบนับหากยังยืนยันรอบใหม่ไม่ได้ แยกรายการที่ยังจับคู่ยอดไม่ได้ไว้ตรวจ
3. ผูก Excel และ PDF ฉบับเก็บตกกับเลขรอบใหม่ แสดงวันและเวลาจับยอดบนใบ ตรวจ F เทียบ snapshot รายแถวก่อนแจก และเก็บเลขรอบกับ SHA ของ Excel ฉบับแจกเพื่อใช้ตอนถอดผลนับ

## ตรวจผลนับจาก PDF

อ่าน [ขั้นตอนและคำสั่ง](references/pdf-review.md) ก่อนทำงาน ใช้ Excel แม่ฉบับที่ StockDay คืนตามหัวและท้ายของ PDF และตรวจ SHA ก่อนกรอก ใช้สคริปต์ `scripts/review-scanned-count.py` ส่งมอบ Excel หลังผ่าน `verify` ครบทุกแถว

ใช้ลำดับ รหัสหรือบาร์โค้ด และหน้าในสแกนผูกผลนับ H–K กับแถวเดิม ยึด F และ A–G ตามฉบับแจก ใส่สูตร L เว้นยอดรวมที่ว่างและเก็บเลขศูนย์จริง ไฮไลต์แถวที่ต้องทวนและตรึงหัวสองแถวด้วย A3 สถานะหลังขั้นนี้คือผลนับรอตรวจ

## ส่งงานผ่าน StockDay และ POS1

ใช้ API ตามสาขาและคลัง 001 Retail โดยสิทธิ์ส่ง Store Close และ StockCount แยกกัน

| สาขา | Store Close | StockCount |
|---|---|---|
| 001 | `/api/store-close-jobs-001` | `/api/stock-count-jobs-001` |
| 003 | `/api/store-close-jobs-003` | `/api/stock-count-jobs-003` |
| 004 | `/api/store-close-jobs-004` | `/api/stock-count-jobs-004` |
| 005 | `/api/store-close-jobs` | `/api/stock-count-jobs-005` |

ใช้คีย์ SUBMIT ของสาขาใน Secrets หรือคีย์รายขอบเขตที่ได้รับอนุญาตผ่าน Render ภายในหน่วยความจำ ห้ามพิมพ์ค่าคีย์หรือส่งคีย์ Receiver ให้ Cloud สำหรับ 005 เส้นทาง `/api/stock-count-jobs` เดิมเก็บหลักฐานสองไฟล์ที่บันทึกเมื่อ 3 ธ.ค. 2569 ส่วนไฟล์ใหม่และ Prepare ใช้เส้นทาง -005

1. งานนับจริง รอปิดผลัดครบ ขอ Store Close Preview ตรวจบิลพร้อม/ข้าม และ `preview.backupCapacity` (ปลายทาง, databaseBytes, freeBytes, requiredBytes, ready) ให้ ready=true ก่อน POST `/{jobId}/authorize` ด้วย `{"confirm":true,"requireBackupCapacity":true}` Receiver ตรวจพื้นที่ซ้ำก่อนเขียนจริง โดย 003 ใช้ `C:\ProgramData\SCStockCount003\Backups` ตามที่ยืนยันแล้ว และสาขาอื่นใช้โฟลเดอร์ที่ adapter ระบุ เกณฑ์ไฟล์ฐานที่จัดสรรบวกพื้นที่เผื่อ 1 GiB ถ้าข้อมูลพื้นที่ยังไม่มีให้ตรวจรุ่น Receiver และขอหลักฐานจาก POS1; ถ้าพื้นที่ไม่พอให้รายงานที่ว่าง/ต้องการและรอจัดการพื้นที่ ไม่ลบไฟล์สำรองเอง กรณี `blocked/backup_space_insufficient` หรือ `backup_failed_before_posting` ใช้เลขงานเดิม recheck หลังแก้พื้นที่แล้ว; `needs_review/processor_outcome_unknown` ต้องอ่าน Ada/Stock Card/backup ก่อนกู้คิว รอ Store Close completed พร้อมผลทั้งสามงาน ตรวจบิลข้ามและสำรอง จากนั้น POST StockCount `/prepare` ด้วย requestId ใหม่ รอ `snapshot_ready` ที่สัมพันธ์กับ Morning Full Sync ขึ้น APPLIED
2. ดึง `/snapshot/{syncRunId}` และ Excel ของหมวดจากคิวสาขาเดียวกัน รักษา F ของฉบับแจกตลอดรอบนับนั้น ก่อนบันทึกผลนับจริงของวันธุรกิจปัจจุบันให้ประมวลผลและ Morning ใหม่อีกครั้งโดยยังคง F เดิมในไฟล์ที่แจกจริง
3. ใช้ Excel ผลนับที่ผู้ใช้ตรวจแล้ว POST ตัวไฟล์ไปที่ StockCount `?runId={syncRunId}` รอ Preview จาก POS1 ตรวจจำนวนแถว H ยอดศูนย์ รายการพัก และ SHA-256 ให้ตรง เมื่อผู้ใช้สั่งบันทึกจึง POST `/{jobId}/authorize-save` ด้วย `confirmUnapproved: true` และ `sourceSha256` ของไฟล์เดิม รอ saved และรายงานเลขใบ, จำนวนรายการ, approved=0 และ jobId

### TEST ระหว่างวันของ 003 และ 005

เมื่อผู้ใช้อนุญาตให้ทดสอบระหว่างผลัดเปิด ให้ใช้ Morning APPLIED และ snapshot ของวันนั้นที่ตรงสาขา/คลัง เลือกหนึ่งรายการที่ทะเบียนผ่านและยอดปัจจุบันตรง F กรอก H=F ใส่ท้ายหัวเรื่อง A1 ` | [TEST]` ส่งด้วย `?runId={syncRunId}&pilot=1` ตรวจ Preview หนึ่งแถวและใช้ jobId/hash เดิมตอนบันทึกใบ TEST เฉพาะที่ผู้ใช้อนุญาต เลขใบต้องขึ้นต้น `TEST00326-` หรือ `TEST00526-` ตามสาขา มี approved=0 และไม่เปลี่ยนยอดสต๊อก งานนับจริงยังยึดขั้นตอนหลังปิดผลัดและเลขเอกสาร IU ตามปกติ
