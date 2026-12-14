"""Fictional encrypted message-bank fixture, no actual ROM text."""
import struct
import unittest
from openwalker_extractor.formats import FormatError
from openwalker_extractor.route_text import course_text, read_course_descriptions, _message

def encode_bank(messages):
    count=len(messages)
    key=0x14e2
    table=bytearray(struct.pack("<HH",count,key))
    content=bytearray()
    special={" ":0x1de,".":0x1ae,",":0x1ad,"!":0x1ab,"-":0x1be,"é":0x188,"’":0x1b3,"\n":0xe000}
    for index,text in enumerate(messages,1):
        codes=[]
        for c in text:
            if "A"<=c<="Z":codes.append(0x12b+ord(c)-ord("A"))
            elif "a"<=c<="z":codes.append(0x145+ord(c)-ord("a"))
            elif "0"<=c<="9":codes.append(0x121+ord(c)-ord("0"))
            else:codes.append(special[c])
        codes.append(0xffff)
        mask=(765*index*key)&0xffff;mask|=mask<<16
        table+=struct.pack("<II",(4+8*count+len(content))^mask,len(codes)^mask)
        seed=index*596947&0xffff
        for value in codes:
            content+=struct.pack("<H",value^seed)
            seed=(seed+18749)&0xffff
    return bytes(table+content)

class RouteTextTests(unittest.TestCase):
    def test_independent_course_ids(self):
        messages=[""]*157
        messages[91]="Refreshing Field";messages[117]="Amity Meadow"
        for i in range(27):messages[119+i]=f"Fictional course {i}. Pokémon stroll.\nA sunny path."
        bank=encode_bank(messages)
        result=course_text(bank)
        self.assertEqual(len(result),27)
        self.assertEqual(result["0"],"Fictional course 0. Pokémon stroll. A sunny path.")
        self.assertTrue(result["26"].startswith("Fictional course 26."))
        self.assertNotEqual(result["0"],result["8"])
        with self.assertRaises(FormatError):course_text(bank[:100])
        messages[117]="Wrong"
        with self.assertRaises(FormatError):course_text(encode_bank(messages))
    def test_bounds_and_optional_fallback(self):
        with self.assertRaises(FormatError):_message(b"bad",0)
        class Missing:
            game_code="IPGE"
            def file_at(self,path):raise FormatError("not present")
        self.assertEqual(read_course_descriptions(Missing()),{})
