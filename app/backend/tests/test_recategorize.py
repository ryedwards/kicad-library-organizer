from types import SimpleNamespace as NS

from kilo import recategorize


def test_suggests_a_category_from_the_description():
    mcu = NS(category="MSC", fields={"Description": "STMicroelectronics Arm Cortex-M33 MCU, 4096KB flash, LQFP144"})
    assert recategorize.suggest(mcu) == "MCU"
    assert recategorize.suggest(NS(category="MCU", fields=mcu.fields)) is None   # already there
    assert recategorize.suggest(NS(category="MSC", fields={"Description": "thing"})) is None
