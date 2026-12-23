import tempfile
import unittest
from pathlib import Path
import xml.etree.ElementTree as ET
from tracking import Tracker, Detection, assignment
import numpy as np
from elan_export import export_eaf


def det(t,x,score=.9,color=(1.,0.)):
    return Detection(t,(x,0,x+40,100),score,color)


class TrackingTests(unittest.TestCase):
    def test_backward_extension(self):
        tracker=Tracker()
        tracker.step(0,[det(0,0,.2)])
        tracker.step(100,[det(100,10,.3)])
        for t,x in [(200,20),(300,30),(400,40)]:
            tracker.step(t,[det(t,x)])
        pts=list(tracker.result().values())[0]
        self.assertEqual([p[0] for p in pts],[0,100,200,300,400])
        self.assertTrue(all(len(p)==6 for p in pts))

    def test_appearance_rejection(self):
        tracker=Tracker()
        tracker.step(0,[det(0,0,.2,(0.,1.))])
        for t,x in [(100,10),(200,20),(300,30)]:
            tracker.step(t,[det(t,x)])
        self.assertEqual(list(tracker.result().values())[0][0][0],100)

    def test_ambiguity_rejection(self):
        tracker=Tracker()
        tracker.step(0,[det(0,0,.2),det(0,1,.2)])
        for t,x in [(100,10),(200,20),(300,30)]:
            tracker.step(t,[det(t,x)])
        self.assertEqual(list(tracker.result().values())[0][0][0],100)

    def test_one_to_one(self):
        tracker=Tracker()
        for t,x in [(0,0),(100,10),(200,20)]:
            tracker.step(t,[det(t,x),det(t,120-x,color=(0.,1.))])
        tracks=list(tracker.result().values())
        self.assertEqual(len(tracks),2)
        self.assertEqual([p[1] for p in tracks[0]],[0,10,20])
        self.assertEqual([p[1] for p in tracks[1]],[120,110,100])

    def test_quality_records_recovered_prefix_and_gap(self):
        tracker=Tracker()
        tracker.step(0,[det(0,0,.2)])
        tracker.step(100,[det(100,10,.3)])
        for t,x in [(200,20),(300,30),(400,40),(700,70)]:
            tracker.step(t,[det(t,x)])
        quality=tracker.quality(1)
        self.assertEqual(quality["first_strong_ms"],200)
        self.assertEqual(quality["recovered_points"],2)
        self.assertEqual(quality["max_gap_ms"],300)

    def test_unmatched_option_and_blocked_assignments(self):
        costs=np.array([[.2,np.inf],[.19,.8]])
        self.assertEqual(assignment(costs),[(0,0),(1,1)])
        self.assertEqual(assignment(np.array([[np.inf],[.3]])),[(1,0)])

    def test_occlusion_and_retirement(self):
        tracker=Tracker(max_gap=900)
        for t,x in [(0,0),(100,10),(200,20),(800,80)]:
            tracker.step(t,[det(t,x)])
        self.assertEqual(len(tracker.result()),1)
        tracker.step(1800,[])
        self.assertNotIn(1,tracker.active)
        self.assertTrue(all(not p.appearance for p in tracker.tracks[1]))
        tracker.step(1900,[det(1900,190)])
        self.assertEqual(len(tracker.result()),1)

    def test_low_confidence_only_never_creates_track(self):
        tracker=Tracker()
        for t in (0,100,200):
            tracker.step(t,[det(t,0,.2)])
        self.assertEqual(tracker.result(),{})

    def test_invalid_time_rejected(self):
        tracker=Tracker()
        tracker.step(100,[])
        with self.assertRaises(ValueError):tracker.step(100,[])


class ExportTests(unittest.TestCase):
    def test_export_preserves_original_and_review(self):
        xml='<ANNOTATION_DOCUMENT><HEADER/><TIME_ORDER/><TIER TIER_ID="T1" LINGUISTIC_TYPE_REF="type"/><LINGUISTIC_TYPE LINGUISTIC_TYPE_ID="type" TIME_ALIGNABLE="true"/></ANNOTATION_DOCUMENT>'
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'input.eaf'; out=Path(d)/'output.eaf'
            src.write_text(xml)
            rows=[dict(track_id=1,start_ms=100,end_ms=400,label='Sample A',status='APPROVED'),
                  dict(track_id=2,start_ms=500,end_ms=900,label='Sample B',status='REVIEW'),
                  dict(track_id=3,start_ms=20,end_ms=100,label='',status='EXCLUDE')]
            self.assertEqual(export_eaf(src,out,rows),(1,2))
            root=ET.parse(out).getroot()
            self.assertEqual([e.text for e in root.findall('.//ANNOTATION_VALUE')],['Sample A'])
            self.assertEqual(len(root.findall('TIER')),2)
            self.assertEqual(src.read_text(),xml)
            with self.assertRaises(ValueError):export_eaf(src,out,rows)

    def test_requires_human_label(self):
        xml='<ANNOTATION_DOCUMENT><HEADER/><TIME_ORDER/><TIER TIER_ID="T1" LINGUISTIC_TYPE_REF="type"/><LINGUISTIC_TYPE LINGUISTIC_TYPE_ID="type" TIME_ALIGNABLE="true"/></ANNOTATION_DOCUMENT>'
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'input.eaf'; out=Path(d)/'output.eaf'; src.write_text(xml)
            with self.assertRaises(ValueError):
                export_eaf(src,out,[dict(track_id=1,start_ms=1,end_ms=2,label='',status='APPROVED')])
            self.assertFalse(out.exists())

    def test_controlled_vocabulary_and_source_integrity(self):
        xml='<ANNOTATION_DOCUMENT><HEADER/><TIME_ORDER/><TIER TIER_ID="T1" LINGUISTIC_TYPE_REF="type"/><LINGUISTIC_TYPE LINGUISTIC_TYPE_ID="type" TIME_ALIGNABLE="true" CONTROLLED_VOCABULARY_REF="cv"/><CONTROLLED_VOCABULARY CV_ID="cv"><CV_ENTRY_ML CVE_ID="cve1"><CVE_VALUE LANG_REF="und">Sample C</CVE_VALUE></CV_ENTRY_ML></CONTROLLED_VOCABULARY></ANNOTATION_DOCUMENT>'
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'input.eaf'; out=Path(d)/'out.eaf'; src.write_text(xml)
            row=dict(track_id=1,start_ms=25,end_ms=50,label='Wrong',status='APPROVED')
            with self.assertRaises(ValueError):export_eaf(src,out,[row])
            self.assertFalse(out.exists())
            row['label']='Sample C'
            self.assertEqual(export_eaf(src,out,[row]),(1,1))
            self.assertEqual(ET.parse(out).find('.//ALIGNABLE_ANNOTATION').get('CVE_REF'),'cve1')
            self.assertEqual(src.read_text(),xml)

    def test_existing_tier_rejected(self):
        xml='<ANNOTATION_DOCUMENT><HEADER/><TIME_ORDER/><TIER TIER_ID="T1" LINGUISTIC_TYPE_REF="type"><ANNOTATION/></TIER><LINGUISTIC_TYPE LINGUISTIC_TYPE_ID="type" TIME_ALIGNABLE="true"/></ANNOTATION_DOCUMENT>'
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'input.eaf'; out=Path(d)/'out.eaf'; src.write_text(xml)
            row=dict(track_id=1,start_ms=25,end_ms=50,label='',status='REVIEW')
            with self.assertRaises(ValueError):export_eaf(src,out,[row])
            self.assertFalse(out.exists())

if __name__=="__main__":
    unittest.main()
