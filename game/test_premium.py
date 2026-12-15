import json
from unittest.mock import patch
from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from .models import PremiumOrder, AdminSwitch
from .premium import verify_checkout, record_payment, record_refund, status, active, webhook_secret, PLANS

class PremiumTests(TestCase):
    def setUp(self):
        AdminSwitch.objects.create(pk="premium-sales",enabled=True)

    def test_sales_disabled(self):
        AdminSwitch.objects.filter(pk="premium-sales").update(enabled=False)
        order=PremiumOrder.objects.create(player="tg:123",days=30,stars=100)
        data={"from":{"id":123},"id":"checkout","invoice_payload":"nex:"+str(order.pk),"currency":"XTR","total_amount":100}
        self.assertFalse(verify_checkout(data))
        order.checkout_id="approved-before-close"
        order.save(update_fields=["checkout_id"])
        data["telegram_payment_charge_id"]="already-paid"
        self.assertTrue(record_payment(123,data)[1])
        self.assertTrue(active("tg:123"))

    def test_plan_validation_and_duplicate(self):
        order=PremiumOrder.objects.create(player="tg:123",days=30,stars=PLANS[30])
        data={"from":{"id":123},"id":"checkout","invoice_payload":"nex:"+str(order.pk),"currency":"XTR","total_amount":100}
        self.assertFalse(verify_checkout(dict(data,total_amount=1)))
        self.assertFalse(verify_checkout(dict(data,**{"from":{"id":456}})))
        self.assertTrue(verify_checkout(data))
        self.assertTrue(verify_checkout(data))
        self.assertFalse(verify_checkout(dict(data,id="other")))
        self.assertFalse(active("tg:123"))
        data["telegram_payment_charge_id"]="charge-test"
        row,new=record_payment(123,data)
        self.assertTrue(new)
        first=status("tg:123")["expires"]
        self.assertFalse(record_payment(123,data)[1])
        self.assertEqual(status("tg:123")["expires"],first)
        record_refund(123,data)
        self.assertFalse(active("tg:123"))

    def test_extension(self):
        now=timezone.now()
        PremiumOrder.objects.create(player="tg:123",days=7,stars=30,paid_at=now)
        PremiumOrder.objects.create(player="tg:123",days=30,stars=100,paid_at=now+timedelta(seconds=1))
        from .premium import expires
        self.assertEqual(expires("tg:123"),now+timedelta(days=37))
        self.assertFalse(active("guest:test"))

    @patch.dict("os.environ",{"BOT_TOKEN":"test:token"})
    @patch("game.premium.bot")
    def test_webhook_secret_and_invoice(self, bot):
        payload={"callback_query":{"id":"cb","from":{"id":123},"message":{"chat":{"id":123,"type":"private"}},"data":"nex-premium:30"}}
        path="/telegram/nex-premium"
        self.assertEqual(self.client.post(path,json.dumps(payload),content_type="application/json").status_code,403)
        self.assertEqual(self.client.post(path,json.dumps(payload),content_type="application/json",HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN=webhook_secret()).status_code,200)
        self.assertEqual(bot.call_args.kwargs["currency"],"XTR")
        self.assertEqual(bot.call_args.kwargs["prices"][0]["amount"],100)
        self.assertFalse(active("tg:123"))

    def test_guest_cannot_use_deep_analysis(self):
        import uuid
        self.client.post("/api/auth",json.dumps({"initData":""}),content_type="application/json")
        response=self.client.post("/api/room/"+str(uuid.uuid4())+"/analysis/deep",json.dumps({"ply":1}),content_type="application/json")
        self.assertEqual(response.status_code,403)
