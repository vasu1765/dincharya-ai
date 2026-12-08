-- Include: attest an approval_consumption intent through the real attestor entry point.
-- In : :'op' (operation uuid)  :'ep' (authority epoch)  :'bind' (binding text)
:at
SELECT beta.attest_journal_intent(:'op','approval_consumption',:'ep',encode(sha256(convert_to(:'op','UTF8')),'hex'),
  :'bind',encode(sha256(convert_to(:'bind','UTF8')),'hex')) \g /dev/null
:su
