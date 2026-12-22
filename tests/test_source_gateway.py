import unittest
from unittest.mock import Mock,patch
import reader_gateway
from source_gateway import GatewayError,clear_cache,fetch_pdf_text

PDF='https://grad.ajou.ac.kr/gs/community/notice.do?mode=download&articleNo=123&attachNo=456'
class PdfGatewayTests(unittest.TestCase):
    def setUp(self):
        clear_cache()
        pace=patch.object(reader_gateway,'_pace');pace.start();self.addCleanup(pace.stop)
    def response(self,**changes):
        r=Mock(status_code=200)
        r.json.return_value={'code':200,'data':{'url':PDF,'httpStatus':200,'content':'官方附件正文与申请时间',**changes}}
        return r
    def test_pdf_is_read_once_and_never_receives_the_translation_key(self):
        with patch.dict('os.environ',{'TRANSLATE_API_KEY':'not-for-reader'}),patch('source_gateway.requests.get',return_value=self.response()) as get:
            self.assertIn('申请时间',fetch_pdf_text(PDF))
            fetch_pdf_text(PDF)
        self.assertEqual(get.call_count,1)
        self.assertNotIn('not-for-reader',str(get.call_args))
    def test_other_or_failed_page_is_not_accepted_as_the_attachment(self):
        for changes in ({'url':'https://external.invalid/'},{'httpStatus':404},{'content':' '}):
            clear_cache()
            with patch('source_gateway.requests.get',return_value=self.response(**changes)):
                with self.assertRaises(GatewayError):fetch_pdf_text(PDF)
    def test_untrusted_attachment_is_rejected_before_network(self):
        with patch('source_gateway.requests.get') as get:
            with self.assertRaises(GatewayError):fetch_pdf_text('https://external.invalid/manual.pdf')
        get.assert_not_called()
    def test_permanent_error_does_not_retry(self):
        with patch('source_gateway.requests.get',return_value=Mock(status_code=401)) as get:
            with self.assertRaisesRegex(GatewayError,'HTTP 401'):fetch_pdf_text(PDF)
        self.assertEqual(get.call_count,1)
