# ผลนับจาก PDF ใน Edit Chavit

ใช้กับ Excel ฉบับแจกที่เก็บแล้วใน StockDay สำหรับคลัง 001 ของสาขา 001, 003, 004 และ 005 ใช้ตัวรันใน `scripts/review-scanned-count.py` ด้วย Python, openpyxl และ PyMuPDF สำหรับอ่านใช้ `SC_STOCKDAY_READ_KEY` ที่มีสิทธิ์ inventory หรือคีย์ประจำสาขาที่ได้รับไว้แล้ว ส่วนคำสั่ง publish ใช้ `STOCK_COUNT_<สาขา>_JOB_SUBMIT_KEY` ของสาขา

## ตอนออกใบนับ

เก็บ Excel และ PDF ฉบับที่จะพิมพ์ทันทีหลังผ่านการตรวจ PDF คำสั่งนี้อ่านลำดับ รหัส และบาร์โค้ดจากตัว PDF จริงเพื่อบันทึกขอบเขตแต่ละหน้า ใช้ `full` สำหรับใบเต็มหมวด และ `catchup` สำหรับใบเก็บตกที่มีคำนี้ในหัว Excel ใช้สำเนาที่ผูก `_SC_RUN` และ `_SC_CUTOFF` ตามสกิล

```sh
python review-scanned-count.py publish --branch 001 --category common --edition catchup \
  --issued issued.xlsx --print-pdf issued.pdf
```

## ตอนรับ PDF สแกน

อ่านหัวและท้ายของสแกนเพื่อยืนยันสาขา คลัง หมวด ใบเต็มหรือเก็บตก เวลาตัดยอด และจำนวนรายการที่พิมพ์ไว้ ตรวจจำนวนหน้าในไฟล์ สแกนต้องครอบคลุมฉบับที่แจกตามขอบเขตบนกระดาษ ถ้า StockDay หาไม่พบหรือพบหลายฉบับ ให้ระบุหลักฐานที่ขาดก่อนสร้างไฟล์ผลนับ

```sh
python review-scanned-count.py fetch --branch 001 --category common --edition catchup \
  --cutoff 2026-12-15T21:14:25+07:00 --rows 975 --scan counted.pdf \
  --issued issued.xlsx --manifest manifest.json
```

อ่าน H–K จากภาพทีละหน้า ใช้เลขลำดับและรหัสหรือบาร์โค้ดที่อ่านได้จากกระดาษยืนยันทุกแถว ถ้าตัวที่อ่านมาขัดกับฉบับแจก ให้กลับไปดูภาพแถวนั้น ระบุช่องว่างหรืออ่านไม่ได้เป็น `null` และเลขศูนย์ที่เขียนจริงเป็น `0` ใช้ `note` ระบุสาเหตุที่ต้องทวน ห้ามนำยอดย่อยหรือยอดระบบมาแทนช่องรวมที่ว่าง

สร้าง `observations.json` โดยใช้ SHA สแกนและ SHA Excel จาก `manifest.json` รายการเรียงตามหน้ากระดาษและลำดับที่พิมพ์ ระบุ `page`, `sequence`, `sku` หรือ `barcode` ที่อ่านได้ และ `counts` สี่ค่าตาม H–K เมื่ออ่านได้ทั้งสองรหัสให้ส่งทั้งคู่

```json
{"scanSha256":"…","issuedSha256":"…","rows":[{"page":1,"sequence":1,"sku":"EXAMPLE","counts":[4,1,3,null]}]}
```

```sh
python review-scanned-count.py build --scan counted.pdf --issued issued.xlsx \
  --manifest manifest.json --observations observations.json --output checked.xlsx
python review-scanned-count.py verify --issued issued.xlsx --manifest manifest.json --output checked.xlsx
```

ส่ง Excel และรายงานจำนวนแถวที่เทียบ A–G ตรง จำนวน H ที่เป็นตัวเลข จำนวนศูนย์ ช่องรวมว่าง และแถวรอทวน งานส่งผลนับกลับ Ada ใช้โฟลว Preview และบันทึกร่างแยกตามคำสั่งผู้ใช้

