import csv,json
from pathlib import Path
import matplotlib
import os
matplotlib.use('Agg')
os.chdir(Path(__file__).resolve().parent)
Path('figures').mkdir(exist_ok=True)
import matplotlib.pyplot as plt
import numpy as np
plt.rcParams.update({'font.size':10,'axes.spines.top':False,'axes.spines.right':False,'axes.labelcolor':'#192e42','text.color':'#192e42','axes.titleweight':'bold','figure.dpi':180})
navy,teal,orange,slate='#204462','#007c83','#b04b2b','#8194a6'
def save(fig,name):
    fig.savefig(f'figures/{name}.png',bbox_inches='tight',pad_inches=.12,facecolor='white')
    plt.close(fig)
def read(name):return list(csv.DictReader(open(name,encoding='utf-8-sig')))
rs=read('annual_population.csv')
fig,axes=plt.subplots(2,1,sharex=True,figsize=(8,5.1),layout='constrained')
for ax,metric,ylabel in zip(axes,['over_100mm','max_abs_mm_year'],['Aantal SVAT-jaarparen >100 mm','Jaarmaximum |MSW8| (mm/jaar)']):
    ax.axvspan(1969.5,2009.5,color=slate,alpha=.12)
    ax.axvspan(2009.5,2019.5,color=teal,alpha=.12)
    ax.axvspan(2019.5,2022.5,color=orange,alpha=.12)
    for group,color in [('LWKM',navy),('outside_LWKM',orange)]:
        sub=[r for r in rs if r['population']==group]
        ax.plot([int(r['year']) for r in sub],[float(r[metric]) for r in sub],'.-',lw=1,ms=3,color=color,label='LWKM' if group=='LWKM' else 'Buiten LWKM')
    ax.set_ylabel(ylabel); ax.grid(axis='y',alpha=.2); ax.set_xlim(1969.5,2022.5)
axes[0].legend(loc='upper right',frameon=False,ncol=2)
axes[1].set_yscale('log'); axes[1].set_xlabel('Jaar')
axes[1].axhline(100,ls='--',c=slate,lw=.8)
for x,t in [(1988,'Laag 1'),(2014.5,'Native'),(2021,'L1+2')]:
    axes[0].text(x,.98,t,transform=axes[0].get_xaxis_transform(),ha='center',va='top',fontsize=8)
axes[0].set_ylim(top=axes[0].get_ylim()[1]*1.18)
save(fig,'jaarresten')
v=json.loads(Path('qdr_referentietoets.json').read_bytes())
fig, axes=plt.subplots(1,2,figsize=(8,2.7),layout='constrained')
labels=['Geografische\npartitie','Bronkoppeling\nv03/v04','Uit balans\nafgeleid']
keys=['geographic','mapped','balance_implied']
for ax,field,factor,title in [(axes[0],'relative_abs_error',100,'Relatieve absolute volumeafwijking (%)'),(axes[1],'over_1mm',1,'SVAT-decadeparen boven 1 mm')]:
    vals=[v[k][field]*factor for k in keys]
    bars=ax.bar(labels,vals,color=[slate,teal,navy],width=.61)
    ax.bar_label(bars,labels=[f'{x:.3f}'.replace('.',',') if factor==100 else f'{int(x):,}'.replace(',','.') for x in vals],padding=4,fontsize=9)
    ax.set_ylim(0,max(vals)*1.31); ax.set_title(title,fontsize=9.5)
axes[0].axhline(.1,c=orange,ls='--',lw=1)
save(fig,'qdr_toets')
rows=[r for r in read('frank_balance_comparison.csv') if r['variant'] in ['A','C']]
fig,axes=plt.subplots(1,2,figsize=(8,2.85),layout='constrained')
for ax,typ,labels in [(axes[0],['old_R0','new_R0'],['R0 vóór WEL','R0 na WEL']), (axes[1],['old_MSW7','new_MSW8'],['MSW7','MSW8'])]:
    for j,(variant,level) in enumerate([('A','SVAT'),('A','HRU'),('C','SVAT'),('C','HRU')]):
        sub=[next(r for r in rows if r['variant']==variant and '_'+level+'_' in r['file'] and r['diagnostic']==k) for k in typ]
        ax.bar(np.arange(2)+(j-1.5)*.19,[float(r['weighted_abs_mm_year']) for r in sub],width=.18,color=[navy,slate,teal,orange][j],label=f'{variant} · {level}')
    ax.set_xticks(range(2),labels);ax.grid(axis='y',alpha=.2)
axes[0].set_ylabel('Gewogen gemiddelde |rest| (mm/jaar)')
axes[1].set_yscale('log'); axes[1].set_title('Logaritmische schaal',fontsize=9)
axes[0].legend(loc='upper center',ncols=2,fontsize=8,frameon=False)
axes[0].set_ylim(0,.64)
save(fig,'frank_resten')
fig, ax=plt.subplots(figsize=(8,2.55),layout='constrained')
ax.axis('off')
for x,y,t,col in [(0.23,.56,'MetaSWAP\nSVAT-berging en oppervlaktefluxen',teal),(.76,.56,'MODFLOW-laag 1\ncelberging en celbudget',navy)]:
    ax.text(x,y,t,ha='center',va='center',color='white',fontsize=10,bbox=dict(boxstyle='round,pad=.65',facecolor=col,edgecolor='none'))
ax.annotate('',xy=(.59,.58),xytext=(.405,.58),arrowprops=dict(arrowstyle='<->',color=navy,lw=1.6))
ax.text(.5,.71,'Interne uitwisseling',ha='center',fontsize=9)
ax.text(.23,.94,'Neerslag · ET · afstroming',ha='center',fontsize=9)
ax.text(.76,.94,'RIV · DRN · GHB · WEL',ha='center',fontsize=9)
ax.annotate('',xy=(.23,.71),xytext=(.23,.87),arrowprops=dict(arrowstyle='<->',color=navy))
ax.annotate('',xy=(.76,.71),xytext=(.76,.87),arrowprops=dict(arrowstyle='<->',color=navy))
ax.annotate('',xy=(.76,.27),xytext=(.76,.41),arrowprops=dict(arrowstyle='<->',color=navy))
ax.text(.76,.16,'Diepere lagen (FLF) · buurlagen/cellen (netto)',ha='center',fontsize=9)
ax.text(.23,.16,'SVAT-diepte × werkelijk oppervlak → volume',ha='center',fontsize=9)
save(fig,'controlevolumes')
