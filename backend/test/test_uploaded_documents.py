import unittest
from io import BytesIO
from zipfile import ZipFile

from core.agent.contracts import SearchDocsArgs, ToolContext
from core.agent.tools import search_docs
from core.rag.documents import DocumentSource, parse_document, DocumentError


class UploadedDocumentTests(unittest.IsolatedAsyncioTestCase):
    async def test_search_only_uploaded_content(self):
        document = parse_document('实验记录.txt', '月桂项目预算为 54321 元。'.encode())
        source = DocumentSource('file1', document.filename, document.revision, document.chunks)
        context = ToolContext(1, allowed_kbs=frozenset({'uploads'}), documents=(source,))
        result = await search_docs(SearchDocsArgs(query='月桂项目预算'), context)
        self.assertEqual(result.status, 'ok')
        evidence = result.evidence[0]
        self.assertEqual(evidence.title, '实验记录.txt')
        self.assertEqual(evidence.source_id, 'file1')
        self.assertIn('54321', evidence.excerpt)
        self.assertEqual(evidence.revision, document.revision)
        self.assertEqual(evidence.urls, [])
        result = await search_docs(SearchDocsArgs(query='后母戊青铜方鼎'), context)
        self.assertEqual(result.status, 'empty')

    def test_docx_markdown_and_bad_upload(self):
        stream = BytesIO()
        with ZipFile(stream, 'w') as archive:
            archive.writestr('word/document.xml',
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                '<w:body><w:p><w:r><w:t>测试文档</w:t></w:r></w:p></w:body></w:document>')
        docx = parse_document('报告.docx', stream.getvalue())
        self.assertIn('测试文档', docx.chunks[0]['text'])
        markdown = parse_document('报告.md', '# 测试\n项目记录'.encode())
        self.assertIn('项目记录', markdown.chunks[0]['text'])
        for filename, data in [('a.exe', b'xyz'), ('a.txt', b''), ('a.pdf', b'not a pdf')]:
            with self.assertRaises(DocumentError):
                parse_document(filename, data)

    def test_pdf_text_and_page_location(self):
        from PyPDF2 import PdfWriter
        from PyPDF2.generic import DictionaryObject, NameObject, DecodedStreamObject

        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        writer.add_blank_page(width=200, height=200)
        page = writer.pages[1]
        font = DictionaryObject({
            NameObject('/Type'): NameObject('/Font'),
            NameObject('/Subtype'): NameObject('/Type1'),
            NameObject('/BaseFont'): NameObject('/Helvetica'),
        })
        page[NameObject('/Resources')] = DictionaryObject({
            NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})
        })
        stream = DecodedStreamObject()
        stream.set_data(b'BT /F1 12 Tf 20 100 Td (Budget 67890) Tj ET')
        page[NameObject('/Contents')] = writer._add_object(stream)
        output = BytesIO()
        writer.write(output)
        pdf = parse_document('budget.pdf', output.getvalue())
        self.assertIn('Budget 67890', pdf.chunks[0]['text'])
        self.assertIn('第 2 页', pdf.chunks[0]['locator'])
