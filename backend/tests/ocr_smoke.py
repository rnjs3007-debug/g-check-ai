"""Run a local Korean OCR check with a generated fictional image."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR


root = Path(__file__).resolve().parents[2]
model_dir = root / "models" / "rapidocr"
model_dir.mkdir(parents=True, exist_ok=True)
engine = RapidOCR(params={
    "Global.model_root_dir": str(model_dir),
    "Rec.lang_type": LangRec.KOREAN,
    "Rec.model_type": ModelType.MOBILE,
    "Rec.ocr_version": OCRVersion.PPOCRV4,
})
image = Image.new("RGB", (1400, 420), "white")
draw = ImageDraw.Draw(image)
font = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 52)
draw.text((40, 25), "상호: 가상상점", font=font, fill="black")
draw.text((40, 135), "사업자등록번호: 123-45-67890", font=font, fill="black")
result = engine(image)
lines = list(result.txts or [])
print("OCR lines:", lines)
if not any("가상상점" in line for line in lines):
    raise SystemExit("Korean OCR did not recover the fictional business name")
